# Builds dist\Quartermaster.exe: one file, no Python or Node needed on the other PC.
param([string]$Out = 'dist')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)

npm --prefix web ci
if ($LASTEXITCODE) { throw 'npm ci failed' }
npm --prefix web run build
if ($LASTEXITCODE) { throw 'web build failed' }

$hidden = 'win32api', 'win32con', 'win32cred', 'win32event', 'win32file',
    'win32gui', 'win32pipe', 'win32process', 'win32security', 'win32timezone', 'winerror', 'pywintypes'
$imports = $hidden | ForEach-Object { '--hidden-import', $_ }

uv run --locked --group build pyinstaller --noconfirm --clean --onefile --console `
    --name Quartermaster --distpath $Out --workpath build/exe --specpath build/exe `
    --add-data "$PWD\src\quartermaster\static;quartermaster/static" `
    --recursive-copy-metadata quartermaster $imports packaging/exe.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

Get-Item "$Out\Quartermaster.exe"
