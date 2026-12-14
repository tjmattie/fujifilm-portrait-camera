# Fujifilm Portrait Camera

Use a Fujifilm X-S10 and USB HDMI capture card as a 1080p30 camera in Google Meet and Zoom. One tray app applies face-aware blur, skin touch-up and lighting on the CPU. The camera handles eye autofocus. Video stays local until a client uses it. The app records neither audio nor video.

[Download for Windows 11 x64](https://github.com/tjmattie/fujifilm-portrait-camera/releases/latest/download/Fujifilm-Portrait-Camera-win-x64.zip) · [Releases and checksums](https://github.com/tjmattie/fujifilm-portrait-camera/releases/latest)

## Install with Claude Code

> Install, set up and test https://github.com/tjmattie/fujifilm-portrait-camera on this PC. Follow CLAUDE.md.

Read [CLAUDE.md](CLAUDE.md) and use the Windows release asset. GitHub's automatic source archives contain developer files.

## Install manually

1. Download `Fujifilm-Portrait-Camera-win-x64.zip` from the release. Compare its SHA-256 with the corresponding line in `SHA256SUMS.txt`. Extract the whole ZIP into a permanent local folder such as `%LOCALAPPDATA%\FujifilmPortrait\app`.
2. Run **PortraitSetup.exe** as your normal Windows user. Keep both EXEs and the entire `_internal` folder together. The setup program checks the runtime and face model, registers the DirectShow camera under your account, creates a desktop shortcut and starts the hidden USB listener. First installation enables start at sign-in.
3. Connect the camera and run the [local checks](CLAUDE.md#verify). No separate Python, pip, PowerShell script, FFmpeg, Git, Visual C++ installer, OBS, GPU or GitHub login is needed.

The two programs and camera DLL have self-signed Authenticode signatures. Windows may report an unknown publisher. The project certificate SHA-256 fingerprint is `F55A0A9444AA01ED0BDCCADF753BE22165E6F141D1ABF51F8059AFF96281AA09`. Use this build only where your organization permits this application and its in-process DirectShow DLL. If device policy blocks it, stop and record the exact message. Leave security settings and certificate trust stores unchanged.

## Connect and use

1. Set the X-S10 to Movie mode, clean HDMI, Full HD 29.97P, Continuous AF, Multi and Face Detection On with Eye Auto. Connect micro-HDMI to the tested USB Video capture card (`534D:2109`). Camera USB alone can start the tray but the card supplies video.
2. Select **Fujifilm Portrait Camera** in Meet and Zoom. Reserve **USB Video** for the panel. Leave the meeting app's own background blur, touch-up and lighting off. Use your normal microphone.
3. Click the camera icon under **^** near the clock or open the **Fujifilm Portrait Camera** desktop shortcut. **Ready** waits for a request. **Sending** indicates active capture. Video settings and pre-call screens count as requests.

The five sliders change all clients live. First-run values are 14 px outer blur, 0% clear margin, 99% fade width, 40% skin touch-up and 48% auto lighting. The panel saves your settings in `%LOCALAPPDATA%\FujifilmPortrait\settings.json` outside the application folder. Increase clear margin to protect hair or headphones. **If the face leaves the frame, the effects fade and the room may become visible.**

**Show preview** opens a resizable, mirrored 16:9 comparison. Original and Split affect only that local view. Use **Hide preview** while in a call. **Stop camera** pauses capture and sends black until you select **Resume automatic**.

**Start at sign-in** runs a small listener. It waits for the camera or card, starts the panel in the tray and restarts it after an unexpected exit. The panel releases the card about a second after the last request and local preview close. The camera body stays powered. **×** hides the panel. **Exit** stops both processes until the next manual launch or enabled sign-in.

## Update or remove

Outside a call, use **Exit** in the panel and fully quit clients using the camera, including background Chrome processes. For an update, keep the previous ZIP, extract the verified replacement into the same installation folder and run **PortraitSetup.exe** again. Keep the folder path stable to preserve the camera registration and sign-in preference.

For removal run `.\PortraitSetup.exe remove` in the application folder before deleting it. This removes the current user's camera registration, startup entry and matching desktop shortcut. Saved preferences are separate.

If upgrading from the original Python installation, first run `.\.venv\Scripts\python.exe -B .\portrait_camera.py remove` in its original folder, then remove its old desktop shortcut. Keep your settings file. Install the new release in a separate permanent folder.

## If the picture is black

Check that the panel is running, unpaused and set to **Sending**. If it stays **Ready**, confirm the virtual camera selection. After a DLL update, fully exit Chrome including background processes and reopen it outside a call. Closing a Meet window can leave an old camera component loaded. Test each client alone with the local preview hidden. If the panel is retrying, free the physical USB Video card and check HDMI and power.

## Developer build

Use a clean Windows x64 Python 3.12 environment with Tk. From the source folder, build the app with the bundled [DirectShow DLL](https://github.com/tjmattie/fujifilm-portrait-camera/blob/main/portrait_camera.cpp) and [YuNet model](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet).

```text
python -m pip install --only-binary=:all: numpy==2.3.5 opencv-python-headless==4.13.0.92 pyinstaller==6.22.3
python -m PyInstaller portrait.spec
```

The two programs share the runtime in `dist\FujifilmPortrait\_internal`. Locally built binaries need their own signatures. Release archives include [YuNet](https://github.com/tjmattie/fujifilm-portrait-camera/blob/main/yunet-LICENSE.txt), [DirectShow BaseClasses](https://github.com/tjmattie/fujifilm-portrait-camera/blob/main/BaseClasses-LICENSE.txt) and runtime notices in `_internal\licenses`. This independent project has no affiliation with Fujifilm.

### Rebuilding the optional native component

To rebuild the included DLL, set `BASECLASSES` to the local folder containing [Microsoft's pinned DirectShow BaseClasses](https://github.com/microsoft/Windows-classic-samples/tree/434f6002bdf9cf9829406c3ff2b33387982d6168/Samples/Win7Samples/multimedia/directshow/baseclasses). In an x64 Native Tools Command Prompt for Visual Studio 2022 with the Windows SDK, run these commands from a source checkout with a clean build directory.

```bat
mkdir build\camera
cl /nologo /c /O2 /MT /EHsc /W3 /DWIN32 /DNDEBUG /D_LIB /DUNICODE /D_UNICODE /D_CRT_SECURE_NO_WARNINGS /I "%BASECLASSES%" /Fobuild\camera\ "%BASECLASSES%\*.cpp"
lib /nologo /OUT:build\strmbase-mt.lib build\camera\*.obj
cl /nologo /c /O2 /MT /EHsc /W3 /DWIN32 /DNDEBUG /DUNICODE /D_UNICODE /D_CRT_SECURE_NO_WARNINGS /I "%BASECLASSES%" /Fobuild\portrait_camera.obj portrait_camera.cpp
link /nologo /DLL /MACHINE:X64 /EXPORT:DllCanUnloadNow /EXPORT:DllGetClassObject /OUT:build\FujifilmPortrait.dll build\portrait_camera.obj build\strmbase-mt.lib strmiids.lib ole32.lib oleaut32.lib user32.lib winmm.lib
```

Check the six exports with `dumpbin /exports build\FujifilmPortrait.dll`. Use that DLL in the source root before packaging if you want your own native build.
