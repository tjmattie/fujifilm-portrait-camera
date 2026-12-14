#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$previewPath = Join-Path $PSScriptRoot 'portrait_preview.py'
$installerPath = Join-Path $PSScriptRoot 'portrait_camera.py'

# These calls pass fixed options, file paths and single-quoted Python snippets.
function Invoke-SetupCommand([string]$FilePath, [string[]]$Arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $FilePath
    $info.Arguments = '"' + ($Arguments -join '" "') + '"'
    $info.WorkingDirectory = $PSScriptRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true

    $parent = [Diagnostics.Process]::GetCurrentProcess()
    $priority = $parent.PriorityClass
    try {
        $parent.PriorityClass = 'BelowNormal'
        $child = [Diagnostics.Process]::Start($info)
    } finally {
        $parent.PriorityClass = $priority
        $parent.Dispose()
    }
    try {
        if (!$child.HasExited -and $child.PriorityClass -ne 'BelowNormal') {
            $child.PriorityClass = 'BelowNormal'
        }
        $stdout = $child.StandardOutput.ReadToEndAsync()
        $stderr = $child.StandardError.ReadToEndAsync()
        $child.WaitForExit()
        $output = ($stdout.Result + [Environment]::NewLine + $stderr.Result).Trim()
        if ($child.ExitCode -ne 0) {
            throw "$FilePath returned $($child.ExitCode). $output"
        }
        return $output
    } finally {
        $child.Dispose()
    }
}

if ($env:OS -ne 'Windows_NT' -or ![Environment]::Is64BitOperatingSystem -or
    [Environment]::OSVersion.Version.Build -lt 22000) {
    throw 'Use Windows 11 x64.'
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run setup in a standard PowerShell session under the user who will use the camera.'
}

Write-Host 'Checking the camera DLL and face model...'
$hashes = @{
    'FujifilmPortrait.dll' = 'b16a9baed9ccab3f5b2b6541d4eafab6a330b3b902e9953c970bc5c38fd2e181'
    'face_detection_yunet_2023mar.onnx' = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
}
foreach ($name in $hashes.Keys) {
    $artifact = Join-Path $PSScriptRoot $name
    if ((Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash -ne $hashes[$name]) {
        throw "SHA-256 check failed for $name. Restore the file from the repository."
    }
}

Write-Host 'Checking Python 3.12 x64, Tk and FFmpeg DirectShow support...'
$python = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$prefix = @('-3.12')
if (!$python) {
    $python = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $prefix = @()
}
if (!$python) { throw 'Install an approved Python 3.12 x64 with Tk and pip on PATH.' }
$probe = "import sys, struct, tkinter; print('%s.%s|%s' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))"
$version = Invoke-SetupCommand $python.Source ($prefix + @('-c', $probe))
if ($version -notmatch '(?m)^3\.12\|64\s*$') {
    throw "Use Python 3.12 x64 with Tk. Found $version."
}
$ffmpeg = Get-Command ffmpeg.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (!$ffmpeg) { throw 'Add an approved FFmpeg build with DirectShow to your sign-in PATH.' }
$devices = Invoke-SetupCommand $ffmpeg.Source @('-hide_banner', '-devices')
if ($devices -notmatch '(?im)^\s*D\s+dshow\s') {
    throw "This FFmpeg lacks DirectShow input support. Check $($ffmpeg.Source)."
}

Write-Host 'Preparing the local Python environment and pinned wheels...'
$venv = Join-Path $PSScriptRoot '.venv'
$console = Join-Path $venv 'Scripts\python.exe'
$windowed = Join-Path $venv 'Scripts\pythonw.exe'
Invoke-SetupCommand $python.Source ($prefix + @('-m', 'venv', $venv)) | Out-Null
if (!(Test-Path -LiteralPath $windowed -PathType Leaf)) { throw "Missing $windowed." }
Invoke-SetupCommand $console @('-m', 'pip', 'install', '--only-binary=:all:',
    'numpy==2.3.5', 'opencv-python-headless==4.13.0.92') | Out-Null
Invoke-SetupCommand $console @('-B', '-c', 'import cv2, numpy, tkinter, portrait_preview; portrait_preview.LiveFeed()') | Out-Null

$desktop = [System.Environment]::GetFolderPath([System.Environment+SpecialFolder]::DesktopDirectory)
$shortcutPath = Join-Path $desktop 'Fujifilm Portrait Camera.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$openPanel = '-B "' + $previewPath + '"'
if ((Test-Path -LiteralPath $shortcutPath) -and
    ($shortcut.TargetPath -ne $windowed -or $shortcut.Arguments -ne $openPanel)) {
    throw "The existing shortcut points to a different installation. Check $shortcutPath."
}

Write-Host 'Registering the camera for this account...'
Invoke-SetupCommand $console @('-B', $installerPath, 'install') | Out-Null
$shortcut.TargetPath = $windowed
$shortcut.Arguments = $openPanel
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.Save()
Start-Process -FilePath $windowed -ArgumentList ($openPanel + ' --tray') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
Write-Host 'Fujifilm Portrait Camera installed. Use the desktop shortcut to open the controls.'
