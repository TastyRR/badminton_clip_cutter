param(
    [string]$Python = ".venv\Scripts\python.exe",
    [string]$Iscc = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $Python -PathType Leaf)) {
    throw "Python not found: $Python. Create .venv and install the build dependencies first."
}
foreach ($file in @("bin\ffmpeg.exe", "bin\ffprobe.exe")) {
    if (-not (Test-Path $file -PathType Leaf)) {
        throw "Required executable not found: $file"
    }
}
if (-not $Iscc) {
    $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($command) {
        $Iscc = $command.Source
    } else {
        $Iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
    }
}
if (-not (Test-Path $Iscc -PathType Leaf)) {
    throw "Inno Setup compiler not found. Install Inno Setup 6 or pass -Iscc."
}

$version = & $Python -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Could not read a three-part release version from pyproject.toml."
}
$output = Join-Path $root "dist\BadmintonClipCutter-Setup-$version.exe"
if (Test-Path $output) {
    throw "Installer already exists: $output. Move or remove it before building again."
}

$temp = Join-Path ([System.IO.Path]::GetTempPath()) ("badminton-build-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $temp | Out-Null
try {
    & $Python -m PyInstaller --noconfirm --onedir --windowed `
        --name BadmintonClipCutter `
        --distpath (Join-Path $temp "dist") `
        --workpath (Join-Path $temp "work") `
        --specpath $temp `
        --add-data "$(Join-Path $root 'bin\ffmpeg.exe');bin" `
        --add-data "$(Join-Path $root 'bin\ffprobe.exe');bin" `
        (Join-Path $root "main_gui.py")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }

    $bundle = Join-Path $temp "dist\BadmintonClipCutter"
    & $Iscc "/DAppVersion=$version" "/DAppSource=$bundle" "packaging\installer.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup failed with exit code $LASTEXITCODE."
    }
    if (-not (Test-Path $output -PathType Leaf)) {
        throw "Installer was not created: $output"
    }
    Write-Host "Installer created: $output"
} finally {
    Remove-Item -LiteralPath $temp -Recurse -Force
}
