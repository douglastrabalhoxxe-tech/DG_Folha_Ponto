param(
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BaseDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path

if ([string]::IsNullOrWhiteSpace($env:FOLHA_PONTO_FULL_BACKUP_KEY)) {
    throw "Defina FOLHA_PONTO_FULL_BACKUP_KEY fora do pacote antes do backup completo."
}
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $BaseDir "runtime\backups_sistema"
}

$pythonCandidates = @(
    (Join-Path $BaseDir ".venv\Scripts\python.exe"),
    (Join-Path $BaseDir "tools\python\python.exe")
)
$Python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $Python) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCommand -and $pythonCommand.Source -notlike "*\Microsoft\WindowsApps\python.exe") {
        $Python = $pythonCommand.Source
    }
}
if (-not $Python) {
    throw "Python com cryptography nao encontrado para o backup completo cifrado."
}

$Helper = Join-Path $BaseDir "scripts\full_backup_package.py"
& $Python $Helper create --base-dir $BaseDir --output-dir $OutputDir
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao criar o backup completo cifrado."
}
