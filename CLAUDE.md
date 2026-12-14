# Install, set up and test Fujifilm Portrait Camera

When the user gives you this repository URL and asks for installation, carry out the steps below on their Windows 11 PC. Work through verification and report results. Keep their current project, Git identity, credentials, security policies, drivers and camera preferences intact. Keep all images local. Follow the organization's approved software and access policies.

## Find the installation

Use the signed-in standard Windows account. Read [README.md](README.md) for requirements and controls. If starting from a URL or a temporary checkout, use PowerShell to locate the permanent installation.

```powershell
$app = Join-Path $env:LOCALAPPDATA 'FujifilmPortrait\app'
$key = 'HKCU:\Software\Classes\CLSID\{4F19EC78-B3A1-47A5-9F68-95D0512487F3}\InprocServer32'
if (Test-Path -LiteralPath $key) {
    $app = Split-Path -Parent (Get-Item -LiteralPath $key).GetValue('')
}
$app
```

- If the folder is absent, clone `https://github.com/tjmattie/fujifilm-portrait-camera.git` into `$app` using existing approved read access. If access fails, report the access needed or use an approved copy of the current main ZIP supplied by the user. Keep tokens out of chat and Git URLs.
- Reuse an existing installation in place. Confirm the repository and branch before running scripts. Preserve unfamiliar folders and local edits. Run subsequent commands from `$app`. Read the checkout's instructions explicitly if the session began elsewhere.

## Install and configure

1. Check the [prerequisites](README.md#install). Resolve missing dependencies with approved per-user packages, refresh the shell's PATH and confirm FFmpeg will also be available at sign-in. Keep the setup CPU-only. If policy blocks a step, report the exact failure and minimum IT request. Continue independent checks.
2. For first installation run `.\setup.ps1`. For a registered Git installation on a clean main branch, run `.\update.ps1` if an update is needed. Use **Exit** in the panel before updating. **×** only hides it. Work outside calls and ask before closing user apps or restarting browsers. If already current and healthy, go straight to verification.
3. Confirm the registry path above resolves to this folder's `FujifilmPortrait.dll`. Check the **Fujifilm Portrait Camera** desktop shortcut opens this installation's controls. Check its current-user sign-in entry under `HKCU:\Software\Microsoft\Windows\CurrentVersion\Run` points to the folder's `.venv\Scripts\pythonw.exe` and `portrait_preview.py` with `--tray`. First installs enable startup. Preserve a user's prior opt-out.
4. Check for the HDMI capture card (`USB\VID_534D&PID_2109`) and a powered X-S10 with clean HDMI. The listener can wait silently without the card. If hardware is missing, finish the software checks and ask once for the physical connection when ready to test.

## Verify

Use local video settings previews only. Keep the microphone and calls untouched. Never join a meeting, transmit video, save frames or override a paused camera.

1. With all previews closed and the panel **Ready**, run the following from the installed folder.

   ```powershell
   & .\.venv\Scripts\python.exe -B .\verify.py
   ```

   Check the exit code and output. After four seconds of warm-up, this reads six seconds of 1080p video in memory. It flags black video, a run of 30 identical frames or delivery below 29 fps. Compare delivered frames with image changes to spot repetition. Confirm the panel returns to **Ready** before testing other clients. If the check fails, use the [picture troubleshooting steps](README.md#if-the-picture-is-black), fix what you can and repeat.
2. Select **Fujifilm Portrait Camera** in Meet alone, then Zoom alone, then both together. Keep the panel's own preview hidden and avoid duplicate meeting-app effects. Check that each app alone triggers **Ready → Sending**, shows the correct moving scene and runs near 30 fps locally. Close each test preview between individual tests. During the shared test, close one preview, confirm the other keeps moving, then close it and verify **Ready**. A second reader can mask a failed activation.
3. Check tray hide and restore, preview resizing and saved slider values. Leave the panel in the tray with its preview closed. If UI access or hardware is missing, group only the outstanding physical or visual checks into one request.
4. Report the installed path and commit, startup state, local video measurements, Meet and Zoom results individually and together, and any pending checks or blockers. Link the [removal instructions](README.md#update-or-remove). Report only observed results for each client.
