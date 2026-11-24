$ErrorActionPreference = 'Stop'
$pythonPath = Join-Path $env:LOCALAPPDATA 'eskola\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Virtual environment missing. Run: python -m venv "$env:LOCALAPPDATA\eskola\venv" and install requirements.txt using that environment.'
}
Push-Location $PSScriptRoot
try {
    & $pythonPath -m flask --app app run @args
    if ($LASTEXITCODE -ne 0) { throw "Flask exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
