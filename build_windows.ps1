$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $pythonCommand = Get-Command python -ErrorAction Stop
    $python = $pythonCommand.Source
}

& $python -m PyInstaller --version
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is missing. Install the build extra with: python -m pip install -e .[build]"
}

$entryPoint = Join-Path $projectRoot "src\offline_quiz\__main__.py"
$sourceRoot = Join-Path $projectRoot "src"
& $python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name OfflinePDFQuiz `
    --paths $sourceRoot `
    --collect-all pymupdf `
    --distpath (Join-Path $projectRoot "dist") `
    --workpath (Join-Path $projectRoot "build\pyinstaller") `
    --specpath (Join-Path $projectRoot "build") `
    $entryPoint

if ($LASTEXITCODE -ne 0) {
    throw "Windows packaging failed with exit code $LASTEXITCODE."
}

Write-Output "Built: $(Join-Path $projectRoot 'dist\OfflinePDFQuiz\OfflinePDFQuiz.exe')"
