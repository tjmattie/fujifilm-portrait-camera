"""Select the known USB capture card and read it through OpenCV DirectShow."""

import ctypes as ct
import re
import uuid

import cv2


_CLSID_SYSTEM_DEVICE_ENUM = uuid.UUID("{62BE5D10-60EB-11D0-BD3B-00A0C911CE86}")
_IID_CREATE_DEVICE_ENUM = uuid.UUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
_CLSID_VIDEO_INPUT = uuid.UUID("{860BB310-5D01-11D0-BD3B-00A0C911CE86}")
_CAPTURE_CARD_ID = re.compile(r"VID_534D&PID_2109&MI_00", re.IGNORECASE)


def com_method(pointer, vtable_index, result_type, *argument_types):
    """Return an unbound COM vtable call taking the c_void_p ``this`` first."""
    table = ct.cast(pointer, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    address = table[vtable_index]
    if not address:
        raise OSError(f"COM interface has no method in vtable slot {vtable_index}.")
    return ct.WINFUNCTYPE(result_type, ct.c_void_p, *argument_types)(address)


def release_com(pointer):
    if pointer:
        com_method(pointer, 2, ct.c_ulong)(pointer)


def video_input_devices():
    """Keep the system enumeration order used by OpenCV's DirectShow backend."""
    ptr, hr = ct.c_void_p, ct.HRESULT
    enumerator, monikers = ptr(), ptr()
    devices = []
    ct.oledll.ole32.CoInitialize(None)
    try:
        ct.oledll.ole32.CoCreateInstance(
            _CLSID_SYSTEM_DEVICE_ENUM.bytes_le, None, 1,
            _IID_CREATE_DEVICE_ENUM.bytes_le, ct.byref(enumerator))
        # ICreateDevEnum::CreateClassEnumerator returns S_FALSE for an empty list.
        result = com_method(enumerator, 3, hr, ptr, ptr, ct.c_uint32)(
            enumerator, _CLSID_VIDEO_INPUT.bytes_le, ct.byref(monikers), 0)
        if result == 1:
            return []
        take = com_method(monikers, 3, hr, ct.c_ulong, ptr, ptr)
        moniker = ptr()
        while take(monikers, 1, ct.byref(moniker), None) == 0:
            name = ct.c_wchar_p()
            try:
                # IMoniker::GetDisplayName exposes the USB identity without opening the device.
                com_method(moniker, 20, hr, ptr, ptr, ptr)(moniker, None, None, ct.byref(name))
                devices.append((len(devices), name.value or ""))
            finally:
                if name:
                    ct.windll.ole32.CoTaskMemFree(ct.cast(name, ptr))
                release_com(moniker)
        return devices
    finally:
        release_com(monikers)
        release_com(enumerator)
        ct.windll.ole32.CoUninitialize()


def capture_card_index():
    devices = video_input_devices()
    matches = [(index, name) for index, name in devices if _CAPTURE_CARD_ID.search(name)]
    if len(matches) == 1:
        return matches[0][0]
    if not matches:
        raise RuntimeError(
            "Connect the HDMI USB Video capture card (534D:2109), then retry. "
            "No other camera will be opened."
        )
    raise RuntimeError(
        "More than one matching USB Video capture device is present. "
        "Disconnect extras so the correct camera can be selected safely."
    )


def virtual_camera_index(clsid):
    """Find a registered software DirectShow camera by its exact CLSID."""
    category = "{" + str(_CLSID_VIDEO_INPUT) + "}"
    camera = "{" + str(uuid.UUID(clsid)) + "}"
    target = f"@device:sw:{category}\\{camera}".casefold()
    matches = [(index, name) for index, name in video_input_devices() if name.casefold() == target]
    if len(matches) == 1:
        return matches[0][0]
    if not matches:
        raise RuntimeError(
            "The Fujifilm Portrait Camera is not registered as a DirectShow camera. "
            "Run setup for this Windows account first."
        )
    raise RuntimeError("More than one DirectShow camera has this CLSID. Reinstall the per-user camera registration.")


def open_physical_capture(index):
    """Open the DirectShow device and request the card's native 1080p MJPEG mode."""
    capture = cv2.VideoCapture(int(index), cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError("Could not open the USB Video capture card. Close other video clients and retry.")
    try:
        # DirectShow renegotiates the subtype on size or rate changes. Select
        # MJPEG last or this card falls back to uncompressed 1080p at 5 fps.
        for prop, value in (
            (cv2.CAP_PROP_FPS, 30),
            (cv2.CAP_PROP_FRAME_WIDTH, 1920),
            (cv2.CAP_PROP_FRAME_HEIGHT, 1080),
            (cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")),
        ):
            capture.set(prop, value)
        width = int(round(capture.get(cv2.CAP_PROP_FRAME_WIDTH)))
        height = int(round(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        if (width, height) != (1920, 1080):
            raise RuntimeError(
                f"Capture card opened at {width}x{height}. Set its HDMI input to 1080p and retry."
            )
        if int(capture.get(cv2.CAP_PROP_FOURCC)) != cv2.VideoWriter_fourcc(*"MJPG"):
            raise RuntimeError("The capture card did not negotiate MJPEG. Reconnect it and retry.")
        return capture
    except Exception:
        capture.release()
        raise


def open_virtual_capture(index):
    """Read the app's own fixed-size I420 source without forcing MJPEG."""
    capture = cv2.VideoCapture(int(index), cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError("Could not open Fujifilm Portrait Camera. Check its per-user registration.")
    width = int(round(capture.get(cv2.CAP_PROP_FRAME_WIDTH)))
    height = int(round(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    if (width, height) != (1920, 1080):
        capture.release()
        raise RuntimeError(
            f"Virtual camera opened at {width}x{height}, expected 1920x1080."
        )
    return capture
