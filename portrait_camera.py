"""Register or remove only this account's x64 DirectShow portrait camera."""

import ctypes
from pathlib import Path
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


def set_startup(enabled):
    """Use this user's Python environment and launch directly to the tray."""
    with winreg.CreateKey(USER, RUN) as key:
        if enabled:
            python = Path(sys.executable).with_name("pythonw.exe")
            script = DLL.with_name("portrait_preview.py")
            if not python.is_file():
                raise FileNotFoundError(python)
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, f'"{python}" -B "{script}" --tray')
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass

if __name__ == "__main__":
    if sys.argv[1:] not in (["install"], ["remove"]):
        sys.exit("Usage: python portrait_camera.py install | remove")
    if sys.maxsize <= 2**32 or ctypes.windll.shell32.IsUserAnAdmin():
        sys.exit("Use 64-bit Python in a normal, non-administrator terminal.")
    try:
        registered = Path(winreg.QueryValue(USER, SERVER))
    except FileNotFoundError:
        registered = None
    if registered and registered != DLL:
        sys.exit(f"Remove the existing registration from its original folder first: {registered}")
    remove = sys.argv[1] == "remove"
    try:
        if not remove:
            # Check the DLL and its runtime before writing any registry values.
            ctypes.WinDLL(str(DLL)).PortraitRequested
            remove = registered is None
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
            remove = False
    finally:
        # A failed first registration follows the same cleanup path as removal.
        if remove:
            set_startup(False)
            for path in (INSTANCE, SERVER, CAMERA):
                try:
                    winreg.DeleteKey(USER, path)
                except FileNotFoundError:
                    pass
    print(f"{NAME} removed for this user." if remove else
          f"{NAME} registered for this user. Keep this folder in place.")
