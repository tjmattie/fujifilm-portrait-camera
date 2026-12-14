"""Current-user setup, removal and verification for Fujifilm Portrait Camera."""

import ctypes as ct
from pathlib import Path
import subprocess
import sys
import winreg

DLL = Path(__file__).resolve().with_name("FujifilmPortrait.dll")
NAME = "Fujifilm Portrait Camera"
CLSID = "{4F19EC78-B3A1-47A5-9F68-95D0512487F3}"
CLASSES = r"Software\Classes\CLSID"
CAMERA = CLASSES + "\\" + CLSID
SERVER = CAMERA + r"\InprocServer32"
INSTANCE = CLASSES + r"\{860BB310-5D01-11D0-BD3B-00A0C911CE86}\Instance" + "\\" + CLSID
USER = winreg.HKEY_CURRENT_USER
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
FROZEN = getattr(sys, "frozen", False)
APP = Path(sys.executable).with_name("FujifilmPortrait.exe" if FROZEN else "pythonw.exe")
ARGS = [] if FROZEN else ["-B", str(DLL.with_name("portrait_preview.py"))]
TRAY = [str(APP), *ARGS, "--tray"]


def set_startup(enabled):
    """Start the hidden USB listener for the signed-in user."""
    with winreg.CreateKey(USER, RUN) as key:
        if enabled:
            if not APP.is_file():
                raise FileNotFoundError(APP)
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(TRAY))
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass


def desktop_shortcut(action):
    """Manage only our own shortcut, including desktops redirected by Windows."""
    from uuid import UUID
    from directshow_capture import com_method, release_com

    desktop = ct.create_unicode_buffer(260)
    ct.oledll.shell32.SHGetFolderPathW(None, 0x10, None, 0, desktop)
    path = Path(desktop.value) / (NAME + ".lnk")
    exists = path.is_file()
    if not exists and action == "remove":
        return
    if not exists and action == "verify":
        raise RuntimeError("Desktop shortcut missing. Run setup again.")

    link, file = ct.c_void_p(), ct.c_void_p()
    text, ptr, hr = ct.c_wchar_p, ct.c_void_p, ct.HRESULT
    ct.oledll.ole32.CoInitialize(None)
    try:
        # IShellLinkW and IPersistFile from the Windows Shell.
        ct.oledll.ole32.CoCreateInstance(
            UUID("00021401-0000-0000-C000-000000000046").bytes_le, None, 1,
            UUID("000214F9-0000-0000-C000-000000000046").bytes_le, ct.byref(link))
        com_method(link, 0, hr, ptr, ptr)(
            link, UUID("0000010b-0000-0000-C000-000000000046").bytes_le, ct.byref(file))
        args = subprocess.list2cmdline(ARGS)
        if exists:
            com_method(file, 5, hr, text, ct.c_uint)(file, str(path), 0)
            target = ct.create_unicode_buffer(32768)
            stored = ct.create_unicode_buffer(32768)
            com_method(link, 3, hr, text, ct.c_int, ptr, ct.c_uint)(link, target, len(target), None, 4)
            com_method(link, 10, hr, text, ct.c_int)(link, stored, len(stored))
            if Path(target.value) != APP or stored.value != args:
                if action == "remove":
                    return
                raise RuntimeError(f"Desktop shortcut points elsewhere. Check {path}.")
            if action == "remove":
                path.unlink()
            return
        com_method(link, 20, hr, text)(link, str(APP))
        com_method(link, 9, hr, text)(link, str(APP.parent))
        com_method(link, 11, hr, text)(link, args)
        com_method(file, 6, hr, text, ct.c_int)(file, str(path), 1)
    finally:
        if file:
            release_com(file)
        if link:
            release_com(link)
        ct.windll.ole32.CoUninitialize()


def unregister():
    set_startup(False)
    for path in (INSTANCE, SERVER, CAMERA):
        try:
            winreg.DeleteKey(USER, path)
        except FileNotFoundError:
            pass


def setup(action):
    if sys.maxsize <= 2**32 or sys.getwindowsversion().build < 22000:
        raise RuntimeError("Use Windows 11 x64.")
    if ct.windll.shell32.IsUserAnAdmin():
        raise RuntimeError("Run under the intended standard user account without elevation.")
    try:
        registered = Path(winreg.QueryValue(USER, SERVER))
    except FileNotFoundError:
        registered = None
    if registered and registered != DLL:
        raise RuntimeError(f"Different camera installation at {registered}. Use its original folder.")
    if action == "remove":
        if registered:
            if ct.WinDLL(str(DLL)).PortraitRequested():
                raise RuntimeError("Close camera clients before removing the camera.")
            desktop_shortcut("remove")
            unregister()
        print(f"{NAME} is unregistered. Saved settings were kept.")
        return

    if not APP.is_file():
        raise FileNotFoundError(APP)
    camera = ct.WinDLL(str(DLL))
    camera.PortraitRequested  # Check the native entry point before registration.
    from portrait_preview import LiveFeed
    LiveFeed()  # Load the bundled face model, Tk, NumPy and OpenCV without opening video.

    if action == "verify":
        if registered is None:
            raise RuntimeError("Camera registration missing. Run setup first.")
        with winreg.OpenKey(USER, INSTANCE) as key:
            if winreg.QueryValueEx(key, "CLSID")[0] != CLSID or winreg.QueryValueEx(key, "FriendlyName")[0] != NAME:
                raise RuntimeError("Incorrect camera device registration. Run setup again.")
        desktop_shortcut("verify")
        try:
            with winreg.OpenKey(USER, RUN) as key:
                startup = winreg.QueryValueEx(key, NAME)[0]
        except FileNotFoundError:
            startup = None
        if startup and startup != subprocess.list2cmdline(TRAY):
            raise RuntimeError("Sign-in points elsewhere. Check Start at sign-in in the panel.")
        print(f"Runtime, model, registration and shortcut OK. Sign-in {'enabled' if startup else 'disabled'}.")
        import verify
        return verify.main()

    try:
        for path, values in (
            (CAMERA, {"": NAME}),
            (SERVER, {"": str(DLL), "ThreadingModel": "Both"}),
            (INSTANCE, {"CLSID": CLSID, "FriendlyName": NAME}),
        ):
            with winreg.CreateKey(USER, path) as key:
                for name, value in values.items():
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        if registered is None:
            set_startup(True)
        desktop_shortcut("install")
        subprocess.Popen(TRAY, cwd=APP.parent, creationflags=subprocess.CREATE_NO_WINDOW)
    except Exception:
        if registered is None:
            unregister()
        raise
    print(f"{NAME} installed. Use the desktop shortcut to show the controls.")


if __name__ == "__main__":
    interactive = FROZEN and len(sys.argv) == 1
    if not interactive and sys.argv[1:] not in (["install"], ["remove"], ["verify"]):
        sys.exit("Usage: PortraitSetup.exe install | verify | remove")
    try:
        result = setup("install" if interactive else sys.argv[1])
    except Exception as exc:
        if interactive:
            ct.windll.user32.MessageBoxW(None, str(exc), NAME, 0x10)
        sys.exit(str(exc))
    if interactive:
        ct.windll.user32.MessageBoxW(
            None, "Installed for this account. Use the desktop shortcut to open controls.", NAME, 0x40)
    sys.exit(result)
