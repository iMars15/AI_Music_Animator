$ErrorActionPreference = 'Stop'

$frontendDir = Split-Path -Parent $PSScriptRoot
$repoDir = Split-Path -Parent $frontendDir
$workspaceDir = Split-Path -Parent $repoDir
$parentWorkspaceDir = Split-Path -Parent $workspaceDir
$toolDir = Join-Path $repoDir '.tools'
if (-not (Test-Path -LiteralPath $toolDir)) { $toolDir = $workspaceDir }
$pythonCandidates = @(
    (Join-Path $repoDir '.venv\Scripts\python.exe'),
    (Join-Path $workspaceDir '.venv\Scripts\python.exe'),
    (Join-Path $parentWorkspaceDir '.venv\Scripts\python.exe')
)
$python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand) { $python = $pythonCommand.Source }
}
if (-not $python) { throw 'Python не найден. Создай .venv и установи requirements.txt.' }

$ffmpegCandidates = @(
    (Join-Path $repoDir '.tools\ffmpeg-8.1.1-essentials_build\bin\ffmpeg.exe'),
    (Join-Path $toolDir 'ffmpeg-8.1.1-essentials_build\bin\ffmpeg.exe')
)
$ffmpeg = $ffmpegCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $ffmpeg) {
    $ffmpegCommand = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($ffmpegCommand) { $ffmpeg = $ffmpegCommand.Source }
}
if (-not $ffmpeg) { throw 'FFmpeg не найден. Положи ffmpeg.exe в .tools\ffmpeg-8.1.1-essentials_build\bin или укажи его в PATH.' }

try { & $python -c 'import PyInstaller' 2>$null } catch { }
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller не установлен. Выполни: python -m pip install -r requirements-build.txt'
}

$buildResources = Join-Path $frontendDir 'build-resources'
New-Item -ItemType Directory -Force -Path $buildResources | Out-Null
Copy-Item -LiteralPath $ffmpeg -Destination (Join-Path $buildResources 'ffmpeg.exe') -Force

$backendDist = [System.IO.Path]::GetFullPath((Join-Path $frontendDir 'backend-dist'))
$frontendRoot = [System.IO.Path]::GetFullPath($frontendDir).TrimEnd('\') + '\'
if (-not $backendDist.StartsWith($frontendRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Отклонена небезопасная цель сборки: $backendDist"
}
if (Test-Path -LiteralPath $backendDist) {
    Remove-Item -LiteralPath $backendDist -Recurse -Force
}

$workPath = Join-Path $toolDir 'pyinstaller-work'
$pyinstallerArgs = @(
    '--noconfirm', '--clean', '--onedir', '--noconsole',
    '--name', 'AI-Music-Animator-Backend',
    '--distpath', (Join-Path $frontendDir 'backend-dist'),
    '--workpath', $workPath,
    '--collect-all', 'librosa',
    '--collect-all', 'faster_whisper',
    '--collect-all', 'ctranslate2',
    '--collect-all', 'av',
    '--collect-binaries', 'scipy',
    '--collect-binaries', 'numba',
    '--collect-binaries', 'llvmlite',
    '--hidden-import', 'uvicorn.logging',
    '--hidden-import', 'uvicorn.loops.auto',
    '--hidden-import', 'uvicorn.protocols.http.auto',
    '--hidden-import', 'uvicorn.lifespan.on',
    '--hidden-import', 'multipart',
    (Join-Path $repoDir 'backend_launcher.py')
)

Push-Location $repoDir
try {
    & $python -m PyInstaller @pyinstallerArgs
    if ($LASTEXITCODE -ne 0) { throw "Сборка Python backend завершилась с кодом $LASTEXITCODE." }
} finally {
    Pop-Location
}

$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
$npmCli = $null
$node = Get-Command node.exe -ErrorAction SilentlyContinue
if (-not $npm) {
    $npmCliCandidates = @(
        (Join-Path $repoDir '.tools\npm-portable\package\bin\npm-cli.js'),
        (Join-Path $workspaceDir 'npm-portable\package\bin\npm-cli.js')
    )
    $npmCli = $npmCliCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $npmCli -or -not $node) {
        throw 'npm не найден. Установи Node.js 24 LTS и снова открой PowerShell.'
    }
}
$builder = Join-Path $frontendDir 'node_modules\.bin\electron-builder.cmd'
if (-not (Test-Path -LiteralPath $builder)) { throw 'Electron-зависимости не установлены. В frontend выполни npm install.' }

Push-Location $frontendDir
try {
    if ($npm) {
        & $npm.Source run build
    } else {
        & $node.Source $npmCli run build
    }
    if ($LASTEXITCODE -ne 0) { throw "Сборка Vue завершилась с кодом $LASTEXITCODE." }
    & $builder --win nsis --x64
    if ($LASTEXITCODE -ne 0) { throw "Сборка Windows installer завершилась с кодом $LASTEXITCODE." }
} finally {
    Pop-Location
}

Write-Host "Готово: $(Join-Path $frontendDir 'release\AI-Music-Animator-Setup-0.1.0.exe')"
