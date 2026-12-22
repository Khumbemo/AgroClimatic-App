# AgroClimatic one-click update for Windows. Double-click update.bat (next to this file) to run it.
#
# 1. Uses an AgroClimatic ZIP you have just downloaded, or opens the download in your browser and
#    waits for it (the browser can reach GitHub even where Git and PowerShell cannot).
# 2. Backs up the data folder (records, accounts, sign-in key) to <your home>\AgroClimatic-backups.
# 3. Copies the new code over this folder. The data folder and .streamlit\secrets.toml are never touched.
# 4. Installs any new Python libraries, then starts the app.

$ErrorActionPreference = 'Stop'
$ZipUrl = 'https://github.com/Khumbemo/AgroClimatic-App/archive/refs/heads/feature/scientific-nursery-app-11984729286802869741.zip'
$App = $PSScriptRoot
$Python = if ($env:AGROCLIMATIC_PYTHON) { $env:AGROCLIMATIC_PYTHON } else { 'C:\ac\Scripts\python.exe' }
$Stamp = Join-Path $App '.last-update'
$MaxWait = 300  # seconds to wait for the browser download

function Say($text, $colour = 'Gray') { Write-Host $text -ForegroundColor $colour }
function Fail($text) {
    Write-Host ''
    Write-Host $text -ForegroundColor Red
    Read-Host 'Press Enter to close'
    exit 1
}
function ZipId($file) { '{0}|{1}|{2}' -f $file.Name, $file.Length, $file.LastWriteTimeUtc.Ticks }
function Find-Zips {
    $folders = @()
    try { $folders += (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path } catch { }
    $folders += (Join-Path $HOME 'Downloads')
    $folders += [Environment]::GetFolderPath('Desktop')
    $folders | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -Unique | ForEach-Object {
        Get-ChildItem -LiteralPath $_ -Filter 'AgroClimatic-App*.zip' -File -ErrorAction SilentlyContinue
    } | Sort-Object LastWriteTime -Descending
}
function Test-Zip($file) {
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $z = [System.IO.Compression.ZipFile]::OpenRead($file.FullName)
        $ok = [bool]($z.Entries | Where-Object { $_.FullName -match '^[^/]+/app\.py$' })
        $z.Dispose()
        return $ok
    } catch { return $false }
}

Say 'AgroClimatic update' 'Cyan'
Say "App folder: $App"

# Only ever update a folder that really is the app.
if (-not ((Test-Path -LiteralPath (Join-Path $App 'app.py')) -and (Test-Path -LiteralPath (Join-Path $App 'agroclimatic')))) {
    Fail 'This file must stay inside the AgroClimatic folder (next to app.py).'
}

# The app should not be running while its files are replaced.
$running = Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue
if ($running) {
    Say ''
    Say 'The app seems to be running. Close it first: click its PowerShell window and press Ctrl + C.' 'Yellow'
    Read-Host 'Then press Enter here to continue'
}

# 1. Find the ZIP.
$last = if (Test-Path -LiteralPath $Stamp) { (Get-Content -LiteralPath $Stamp -Raw).Trim() } else { '' }
$zip = $null
$recent = Find-Zips | Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-24) -and (ZipId $_) -ne $last } | Select-Object -First 1
if ($recent -and (Test-Zip $recent)) {
    Say ''
    Say "Found $($recent.Name), downloaded $($recent.LastWriteTime.ToString('d MMM HH:mm'))."
    $answer = Read-Host 'Update from this file? (Y = yes, N = download a fresh copy)'
    if ($answer -notmatch '^[Nn]') { $zip = $recent }
}
if (-not $zip) {
    $started = Get-Date
    Say ''
    Say 'Opening the download in your browser. If the browser asks, choose Save.' 'Cyan'
    Start-Process $ZipUrl
    Say "Waiting for the download (up to $([int]($MaxWait / 60)) minutes)..."
    $deadline = $started.AddSeconds($MaxWait)
    while ((Get-Date) -lt $deadline -and -not $zip) {
        Start-Sleep -Seconds 2
        $new = Find-Zips | Where-Object { $_.LastWriteTime -ge $started.AddSeconds(-5) } | Select-Object -First 1
        if ($new) {
            $size = $new.Length
            Start-Sleep -Seconds 2
            $new.Refresh()
            if ($new.Length -eq $size -and $size -gt 0 -and (Test-Zip $new)) { $zip = $new }
        }
    }
    if (-not $zip) {
        Fail ("No download arrived. Download the ZIP in your browser from`n$ZipUrl`n" +
            'save it in Downloads, then double-click update.bat again.')
    }
}
Say "Using $($zip.FullName)" 'Green'

# 2. Unpack to a new temporary folder and check it.
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('agroclimatic-update-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip.FullName -DestinationPath $tmp
$src = Get-ChildItem -LiteralPath $tmp -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'app.py') } | Select-Object -First 1
if (-not $src -or -not (Test-Path -LiteralPath (Join-Path $src.FullName 'requirements.txt'))) {
    Fail 'The ZIP does not contain the AgroClimatic app. Download it again.'
}

# 3. Back up the data folder.
$data = Join-Path $App 'data'
if (Test-Path -LiteralPath $data) {
    $backup = Join-Path (Join-Path $HOME 'AgroClimatic-backups') ('data-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    New-Item -ItemType Directory -Path $backup -Force | Out-Null
    Copy-Item -Path (Join-Path $data '*') -Destination $backup -Recurse -Force
    Say "Data backed up to $backup" 'Green'
} else {
    Say 'No data folder here yet (the app will start with set-up).' 'Yellow'
}

# 4. Copy the new code over this folder. Nothing is deleted; data and secrets are excluded.
& robocopy $src.FullName $App /E /IS /IT /R:2 /W:1 /NFL /NDL /NJH /NJS /NP /XD (Join-Path $src.FullName 'data') (Join-Path $App 'data') .git /XF secrets.toml .last-update | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "Copying the new files failed (robocopy code $LASTEXITCODE). Your data was not changed." }
Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
Set-Content -LiteralPath $Stamp -Value (ZipId $zip) -Encoding ASCII
Say 'Code updated.' 'Green'

# 5. Python libraries, then start.
if (-not (Test-Path -LiteralPath $Python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        Say "Creating the Python environment in $(Split-Path (Split-Path $Python))..."
        & py -3.12 -m venv (Split-Path (Split-Path $Python))
        if ($LASTEXITCODE -ne 0) { & py -3 -m venv (Split-Path (Split-Path $Python)) }
    }
    if (-not (Test-Path -LiteralPath $Python)) { Fail "Python was not found at $Python. Install Python 3.12, then run this again." }
}
Say 'Checking Python libraries...'
Set-Location -LiteralPath $App
& $Python -m pip install --disable-pip-version-check -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail 'Installing the Python libraries failed (see the messages above). The code is updated; your data is unchanged.' }

Say ''
Say 'Starting AgroClimatic. It opens in your browser at http://localhost:8501' 'Cyan'
Say 'Keep this window open while you use the app; press Ctrl + C here to stop it.'
& $Python -m streamlit run app.py
Read-Host 'The app has stopped. Press Enter to close'
