# Work laptop setup

Deploy the existing Windows camera from this checkout. Read [README.md](README.md) for prerequisites, controls and removal. Preserve the implementation and personal settings. Keep credentials, images, logs and the Python environment out of Git.

## Install or update

1. Work under the signed-in standard Windows user. Confirm Windows x64, approved Python 3.12 x64 with Tk, FFmpeg with DirectShow on the user's sign-in PATH and the x64 Visual C++ runtime. Use approved user-level tools for missing dependencies. If policy blocks an unsigned DLL, PowerShell or a dependency, report the specific block and the minimum IT request. Leave device drivers, security policies and global Git identity unchanged.
2. Use a permanent local clone. Prefer `%LOCALAPPDATA%\FujifilmPortrait\app`. If the camera is already registered elsewhere, identify that checkout and preserve it. Do not move a live registration.
3. For a new clone run `.\setup.ps1` in PowerShell. For an existing installation use `.\update.ps1` from the installed clone on a clean main branch. Arrange updates outside calls. Ask before closing user apps or restarting a browser. Choose **Exit** in the panel. The **×** button only hides it.
4. Use the provided per-user registration and sign-in mechanism. The listener starts the panel on USB detection and supervises it. Use the desktop shortcut for controls. The internal panel process and listener are both expected. Leave startup preferences as the user set them.

## Verify

- Check the camera registration points at this clone, the shortcut opens the existing panel, and the enabled sign-in command uses this clone's windowed Python with `--tray`. Verify the card is present and FFmpeg offers DirectShow. If hardware is missing, list the checks still pending.
- Run local video settings previews only. Keep audio unchanged. Do not join meetings, transmit footage or save frames. Select **Fujifilm Portrait Camera** and use only its effects. If you cannot operate the UI, ask the user to perform the relevant check.
- With panel preview hidden, test **Meet alone** first, then **Zoom alone**, then both together. Verify **Ready → Sending**, moving video and approximately 30 fps after warm-up. Confirm the remaining client continues when the first closes, followed by **Ready** after both release. A second reader can mask failed activation. If only one client fails, follow the README's black-picture checks.
- Check tray hide and restore, preview resizing, and saved slider values. Leave the app in the tray with the preview closed. Report the installed commit, observed results, pending checks and removal command. Distinguish local frame rate from remote call quality.
