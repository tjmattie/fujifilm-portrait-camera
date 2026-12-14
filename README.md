# Fujifilm Portrait Camera

Use an X-S10 with clean HDMI as a 1080p30 virtual camera in Google Meet and Zoom. A single Windows tray app applies face-aware blur, skin touch-up and lighting on the CPU. The X-S10 handles eye autofocus. Processing stays local and the app captures no audio or recordings.

## Install with Claude Code

> Install, set up and test https://github.com/tjmattie/fujifilm-portrait-camera on this PC. Follow CLAUDE.md.

For this request, read [CLAUDE.md](CLAUDE.md) from `main` and carry out the full workflow through verification. If you started with only the URL, use the permanent clone location below. Keep the camera connected through its HDMI capture card and run video checks outside calls.

## Install

On Windows 11 x64, use a standard user account permitted to run an unsigned DirectShow camera and local PowerShell scripts. You need Git, Python 3.12 x64 with Tk and pip, FFmpeg with DirectShow on your user PATH at sign-in, and the x64 Microsoft Visual C++ runtime. Use your organization's approved sources. Read access to this private repository is enough for installation and updates.

For manual installation, run these commands in PowerShell.

```powershell
git clone https://github.com/tjmattie/fujifilm-portrait-camera.git "$env:LOCALAPPDATA\FujifilmPortrait\app"
Set-Location -LiteralPath "$env:LOCALAPPDATA\FujifilmPortrait\app"
.\setup.ps1
```

Setup verifies the model and DLL, creates a local Python environment, registers the camera for the current user, creates a desktop shortcut and launches the listener. Keep this folder in place. No build, dedicated GPU or OBS installation is required.

## Connect and use

1. Set the X-S10 to Movie mode, clean HDMI, Full HD 29.97P, Continuous AF, Multi and Face Detection On with Eye Auto. Connect micro-HDMI to the tested USB Video capture card (`534D:2109`). Camera USB alone can start the tray but the card supplies video.
2. Select **Fujifilm Portrait Camera** in Meet and Zoom. Reserve **USB Video** for the panel. Leave the meeting app's own background blur, touch-up and lighting off. Use your normal microphone.
3. Click the camera icon under **^** near the clock or open the **Fujifilm Portrait Camera** desktop shortcut. **Ready** waits for a request. **Sending** indicates active capture. Video settings and pre-call screens count as requests.

To test local video, close all camera previews, wait for **Ready** and run `& .\.venv\Scripts\python.exe -B .\verify.py` from the installation folder. This opens the virtual camera for about ten seconds without audio or recording. The [verification checklist](CLAUDE.md#verify) covers Meet and Zoom.

The five sliders change all clients live. First-run values are 14 px outer blur, 0% clear margin, 99% fade width, 40% skin touch-up and 48% auto lighting. The panel saves your settings in `%LOCALAPPDATA%\FujifilmPortrait\settings.json` outside the checkout. Increase clear margin to protect hair or headphones. **If the face leaves the frame, the effects fade and the room may become visible.**

**Show preview** opens a resizable, mirrored 16:9 comparison. Original and Split affect only that local view. Use **Hide preview** while in a call. **Stop camera** pauses capture and sends black until you select **Resume automatic**.

**Start at sign-in** runs a small listener. It waits for the camera or card, starts the panel in the tray and restarts it after an unexpected exit. The panel releases the card about a second after the last request and local preview close. The camera body stays powered. **×** hides the panel. **Exit** stops both processes until the next manual launch or enabled sign-in.

## Update or remove

Outside a call, choose **Exit** in the camera panel and fully quit Meet, Chrome and Zoom. In the clone, run `.\update.ps1` for a clean fast-forward of `main` and repeat setup. Keep the Git clone for updates. A downloaded release archive can run setup but lacks Git history.

To unregister, exit the same apps and run the following in the installed folder before moving or deleting it.

```powershell
& .\.venv\Scripts\python.exe -B .\portrait_camera.py remove
```

This removes the current user's camera registration and sign-in entry. You can then remove the desktop shortcut and clone. Saved preferences are separate.

## If the picture is black

Check that the panel is running, unpaused and set to **Sending**. If it stays **Ready**, confirm the virtual camera selection. After a DLL update, fully exit Chrome including background processes and reopen it outside a call. Closing a Meet window can leave an old camera component loaded. Test each client alone with the local preview hidden. If the panel is retrying, free the physical USB Video card and check HDMI and power.

The [DirectShow source](portrait_camera.cpp) implements the bundled x64 DLL. The [YuNet model](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) ships with its [license](yunet-LICENSE.txt).
