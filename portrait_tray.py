"""Native Windows notification-area controls for the portrait preview."""

import ctypes as ct
import threading
from collections import deque
from ctypes import wintypes as wt
from functools import partial


LRESULT = ct.c_ssize_t
WPARAM = ct.c_size_t
LPARAM = ct.c_ssize_t
CALLBACK = getattr(ct, "WINFUNCTYPE", ct.CFUNCTYPE)
WNDPROC = CALLBACK(LRESULT, wt.HWND, wt.UINT, WPARAM, LPARAM)

WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_NULL = 0x0000
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
WS_POPUP = 0x80000000
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
MF_STRING = 0
MF_SEPARATOR = 0x0800
IDI_SHOW = 1
IDI_TOGGLE = 2
IDI_EXIT = 3


class POINT(ct.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class BITMAPINFOHEADER(ct.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ct.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 1)]


class ICONINFO(ct.Structure):
    _fields_ = [
        ("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
        ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP),
    ]


class WNDCLASSW(ct.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ct.c_int), ("cbWndExtra", ct.c_int),
        ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
    ]


class GUID(ct.Structure):
    _fields_ = [
        ("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
        ("Data4", ct.c_ubyte * 8),
    ]


class _TIMEOUT_VERSION(ct.Union):
    _fields_ = [("uTimeout", wt.UINT), ("uVersion", wt.UINT)]


class NOTIFYICONDATAW(ct.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT),
        ("uFlags", wt.UINT), ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256), ("uTimeoutVersion", _TIMEOUT_VERSION),
        ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
        ("guidItem", GUID), ("hBalloonIcon", wt.HICON),
    ]


class PortraitTray:
    """Own one native tray icon; construct, update, and close on the Tk thread."""

    def __init__(self, root, show, toggle):
        if not hasattr(ct, "WinDLL"):
            raise OSError("PortraitTray requires Windows")
        self.root = root
        self.show = show
        self.toggle = toggle
        self.pending = deque()
        self._thread_id = threading.get_ident()
        self._status = "Fujifilm Portrait Camera"
        self._paused = False
        self._closed = False
        self._added = False
        self._registered = False
        self._hwnd = None
        self._icon = None
        self._hinstance = None
        self._taskbar_created = 0
        self._class_name = f"FujifilmPortraitTray_{id(self):x}"

        self._kernel32 = ct.WinDLL("kernel32", use_last_error=True)
        self._user32 = ct.WinDLL("user32", use_last_error=True)
        self._gdi32 = ct.WinDLL("gdi32", use_last_error=True)
        self._shell32 = ct.WinDLL("shell32", use_last_error=True)
        self._bind_apis()

        try:
            self._hinstance = self._kernel32.GetModuleHandleW(None)
            self._icon = self._make_camera_icon()
            self._wndproc = WNDPROC(self._window_proc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = self._hinstance
            wc.lpszClassName = self._class_name
            if not self._user32.RegisterClassW(ct.byref(wc)):
                self._raise_winerror("RegisterClassW")
            self._registered = True
            self._hwnd = self._user32.CreateWindowExW(
                0, self._class_name, "Portrait tray host", WS_POPUP,
                0, 0, 0, 0, None, None, self._hinstance, None,
            )
            if not self._hwnd:
                self._raise_winerror("CreateWindowExW")
            self._taskbar_created = self._user32.RegisterWindowMessageW("TaskbarCreated")
            if not self._add_icon():
                raise OSError("Windows could not add the portrait tray icon")
        except Exception:
            self.close()
            raise

    def _bind_apis(self):
        self._kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        self._kernel32.GetModuleHandleW.restype = wt.HINSTANCE

        self._user32.RegisterClassW.argtypes = [ct.POINTER(WNDCLASSW)]
        self._user32.RegisterClassW.restype = wt.ATOM
        self._user32.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ct.c_int, ct.c_int,
            ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
        ]
        self._user32.CreateWindowExW.restype = wt.HWND
        self._user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
        self._user32.RegisterWindowMessageW.restype = wt.UINT
        self._user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
        self._user32.DefWindowProcW.restype = LRESULT
        self._user32.DestroyWindow.argtypes = [wt.HWND]
        self._user32.DestroyWindow.restype = wt.BOOL
        self._user32.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
        self._user32.UnregisterClassW.restype = wt.BOOL
        self._user32.CreatePopupMenu.argtypes = []
        self._user32.CreatePopupMenu.restype = wt.HMENU
        self._user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ct.c_size_t, wt.LPCWSTR]
        self._user32.AppendMenuW.restype = wt.BOOL
        self._user32.DestroyMenu.argtypes = [wt.HMENU]
        self._user32.DestroyMenu.restype = wt.BOOL
        self._user32.GetCursorPos.argtypes = [ct.POINTER(POINT)]
        self._user32.GetCursorPos.restype = wt.BOOL
        self._user32.SetForegroundWindow.argtypes = [wt.HWND]
        self._user32.SetForegroundWindow.restype = wt.BOOL
        self._user32.TrackPopupMenu.argtypes = [
            wt.HMENU, wt.UINT, ct.c_int, ct.c_int, ct.c_int, wt.HWND, wt.LPVOID,
        ]
        self._user32.TrackPopupMenu.restype = wt.UINT
        self._user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
        self._user32.PostMessageW.restype = wt.BOOL
        self._user32.CreateIconIndirect.argtypes = [ct.POINTER(ICONINFO)]
        self._user32.CreateIconIndirect.restype = wt.HICON
        self._user32.DestroyIcon.argtypes = [wt.HICON]
        self._user32.DestroyIcon.restype = wt.BOOL

        self._gdi32.CreateDIBSection.argtypes = [
            wt.HDC, ct.POINTER(BITMAPINFO), wt.UINT, ct.POINTER(ct.c_void_p),
            wt.HANDLE, wt.DWORD,
        ]
        self._gdi32.CreateDIBSection.restype = wt.HBITMAP
        self._gdi32.CreateBitmap.argtypes = [ct.c_int, ct.c_int, wt.UINT, wt.UINT, wt.LPVOID]
        self._gdi32.CreateBitmap.restype = wt.HBITMAP
        self._gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
        self._gdi32.DeleteObject.restype = wt.BOOL

        self._shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ct.POINTER(NOTIFYICONDATAW)]
        self._shell32.Shell_NotifyIconW.restype = wt.BOOL

    def _raise_winerror(self, operation):
        error = ct.get_last_error()
        detail = ct.WinError(error) if error else "Windows returned failure"
        raise OSError(f"{operation}: {detail}")

    def _make_camera_icon(self):
        size = 32
        info = BITMAPINFO()
        info.bmiHeader.biSize = ct.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = size
        info.bmiHeader.biHeight = -size
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0
        bits = ct.c_void_p()
        color = self._gdi32.CreateDIBSection(
            None, ct.byref(info), 0, ct.byref(bits), None, 0,
        )
        if not color or not bits.value:
            if color:
                self._gdi32.DeleteObject(color)
            self._raise_winerror("CreateDIBSection")
        mask = self._gdi32.CreateBitmap(size, size, 1, 1, None)
        if not mask:
            self._gdi32.DeleteObject(color)
            self._raise_winerror("CreateBitmap")

        pixels = bytearray(size * size * 4)
        for y in range(size):
            for x in range(size):
                body = 4 <= x <= 27 and 12 <= y <= 25
                hump = 9 <= x <= 20 and 8 <= y < 12
                dx, dy = x - 18, y - 18
                outer_lens = dx * dx + dy * dy <= 49
                inner_lens = dx * dx + dy * dy <= 25
                if not (body or hump):
                    continue
                if outer_lens:
                    rgb = (22, 155, 207) if inner_lens else (177, 199, 210)
                else:
                    rgb = (48, 74, 91)
                if (x, y) == (8, 15):
                    rgb = (244, 191, 79)
                offset = (y * size + x) * 4
                pixels[offset:offset + 4] = bytes((rgb[2], rgb[1], rgb[0], 255))
        ct.memmove(bits, bytes(pixels), len(pixels))

        icon_info = ICONINFO()
        icon_info.fIcon = True
        icon_info.hbmMask = mask
        icon_info.hbmColor = color
        try:
            icon = self._user32.CreateIconIndirect(ct.byref(icon_info))
            if not icon:
                self._raise_winerror("CreateIconIndirect")
            return icon
        finally:
            self._gdi32.DeleteObject(mask)
            self._gdi32.DeleteObject(color)

    def _notify_data(self):
        data = NOTIFYICONDATAW()
        data.cbSize = ct.sizeof(NOTIFYICONDATAW)
        data.hWnd = self._hwnd
        data.uID = 1
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAY
        data.hIcon = self._icon
        tip = self._status
        if not tip.startswith("Fujifilm Portrait Camera"):
            tip = f"Fujifilm Portrait Camera · {tip}"
        data.szTip = tip[:127]
        return data

    def _add_icon(self):
        added = bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ct.byref(self._notify_data())))
        self._added = added
        return added

    def _window_proc(self, hwnd, message, wparam, lparam):
        try:
            if self._taskbar_created and message == self._taskbar_created:
                self._add_icon()
                return 0
            if message == WM_TRAY:
                event = lparam & 0xFFFFFFFF
                if event == WM_LBUTTONUP:
                    self.pending.append(self.show)
                elif event == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            return self._user32.DefWindowProcW(hwnd, message, wparam, lparam)
        except Exception as exc:
            self.pending.append(partial(self.root.report_callback_exception, type(exc), exc, exc.__traceback__))
            return 0

    def _show_menu(self):
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        try:
            label = "Resume automatic" if self._paused else "Stop camera"
            if not self._user32.AppendMenuW(menu, MF_STRING, IDI_SHOW, "Show controls"):
                return
            if not self._user32.AppendMenuW(menu, MF_STRING, IDI_TOGGLE, label):
                return
            if not self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None):
                return
            if not self._user32.AppendMenuW(menu, MF_STRING, IDI_EXIT, "Exit"):
                return
            point = POINT()
            if not self._user32.GetCursorPos(ct.byref(point)):
                return
            self._user32.SetForegroundWindow(self._hwnd)
            command = self._user32.TrackPopupMenu(
                menu, TPM_RIGHTBUTTON | TPM_RETURNCMD,
                point.x, point.y, 0, self._hwnd, None,
            )
            self._user32.PostMessageW(self._hwnd, WM_NULL, 0, 0)
        finally:
            self._user32.DestroyMenu(menu)

        if command == IDI_SHOW:
            self.pending.append(self.show)
        elif command == IDI_TOGGLE:
            self.pending.append(self.toggle)
        elif command == IDI_EXIT:
            self.pending.append(self.root.quit)

    def _check_thread(self):
        if threading.get_ident() != self._thread_id:
            raise RuntimeError("PortraitTray methods must run on the Tk thread")

    def update(self, status, paused):
        """Update the tray tooltip and Stop/Resume menu label."""
        self._check_thread()
        if self._closed:
            raise RuntimeError("PortraitTray is closed")
        self._status = status[:127]
        self._paused = paused
        if not self._shell32.Shell_NotifyIconW(NIM_MODIFY, ct.byref(self._notify_data())):
            was_added = self._added
            if not self._add_icon():
                self._added = was_added

    def close(self):
        """Remove the icon and release its native window and resources."""
        self._check_thread()
        if self._closed:
            return
        self._closed = True
        if self._added:
            self._shell32.Shell_NotifyIconW(NIM_DELETE, ct.byref(self._notify_data()))
            self._added = False
        if self._hwnd:
            self._user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        if self._registered:
            self._user32.UnregisterClassW(self._class_name, self._hinstance)
            self._registered = False
        if self._icon:
            self._user32.DestroyIcon(self._icon)
            self._icon = None
