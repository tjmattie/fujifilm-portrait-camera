# Run from a clean clone, after choosing Exit in the tray.
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $branch = git branch --show-current
    if ($LASTEXITCODE -ne 0 -or $branch -ne 'main') {
        throw 'Run update.ps1 from the main branch of the Git clone.'
    }
    $changes = git status --porcelain
    if ($LASTEXITCODE -ne 0 -or $changes) {
        throw 'Check git status and save local edits before updating.'
    }
    $listener = $null
    try {
        $listener = [Threading.EventWaitHandle]::OpenExisting('Local\FujifilmPortrait.4f19ec78.Controls')
    } catch [Threading.WaitHandleCannotBeOpenedException] {
        # The listener is already closed.
    }
    if ($listener) {
        $listener.Dispose()
        throw 'Choose Exit in Fujifilm Portrait Camera before updating. The window close button only hides it.'
    }
    git fetch origin main
    if ($LASTEXITCODE -ne 0) { throw 'Fetch failed. Check read access to the private repository.' }
    git merge-base --is-ancestor HEAD FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Local history differs from origin/main. Review it before updating.' }
    $cameraChange = git diff --name-only HEAD FETCH_HEAD -- FujifilmPortrait.dll
    if ($LASTEXITCODE -ne 0) { throw 'Could not check for camera component changes.' }
    if ($cameraChange) {
        try {
            $file = [IO.File]::Open((Join-Path $PSScriptRoot 'FujifilmPortrait.dll'), 'Open', 'ReadWrite', 'None')
            $file.Dispose()
        } catch {
            throw 'The camera DLL is in use or read-only. Exit Chrome, Meet and Zoom outside any call, then retry.'
        }
    }
    git merge --ff-only FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Git could not fast-forward the local checkout.' }
    & (Join-Path $PSScriptRoot 'setup.ps1')
} finally {
    Pop-Location
}
