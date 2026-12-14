# Build both Windows entry points over a single, folder-local runtime.
from pathlib import Path
from importlib.metadata import distribution
import sys

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
    VarStruct, VSVersionInfo,
)

version = (1, 1, 0, 0)
base = Path(sys.base_prefix)
data = [
    ("face_detection_yunet_2023mar.onnx", "."),
    ("yunet-LICENSE.txt", "licenses"),
    ("BaseClasses-LICENSE.txt", "licenses"),
    (str(base / "LICENSE.txt"), "licenses/Python"),
    (str(base / "tcl/tk8.6/license.terms"), "licenses/TclTk"),
]
for package in ("numpy", "opencv-python-headless", "pyinstaller"):
    dist = distribution(package)
    for entry in dist.files:
        if ".dist-info" in str(entry) and entry.name.startswith(("LICENSE", "COPYING")):
            data.append((str(dist.locate_file(entry)), "licenses/" + package))

analysis = Analysis(
    ["portrait_preview.py", "portrait_camera.py"],
    binaries=[("FujifilmPortrait.dll", ".")], datas=data,
)
modules = PYZ(analysis.pure)
# OpenCV's optional FFmpeg plug-in is unused by the DirectShow readers.
binaries = [item for item in analysis.binaries if "opencv_videoio_ffmpeg" not in item[0].lower()]
programs = []
for script, name, description, console in (
    ("portrait_preview", "FujifilmPortrait", "Portrait camera and tray controls", False),
    ("portrait_camera", "PortraitSetup", "Portrait camera setup and verification", True),
):
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=version, prodvers=version, fileType=1, OS=0x40004),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", description),
                StringStruct("OriginalFilename", name + ".exe"),
                StringStruct("ProductName", "Fujifilm Portrait Camera"),
                StringStruct("FileVersion", ".".join(map(str, version))),
                StringStruct("ProductVersion", ".".join(map(str, version[:3]))),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
    hooks = analysis.scripts[:-2]
    entry, = [item for item in analysis.scripts[-2:] if item[0] == script]
    programs.append(EXE(modules, hooks + [entry], exclude_binaries=True, name=name,
                        version=info, console=console, upx=False))

COLLECT(*programs, binaries, analysis.datas, name="FujifilmPortrait", upx=False)
