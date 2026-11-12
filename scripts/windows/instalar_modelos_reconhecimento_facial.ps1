param(
    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

$installer = Join-Path $ProjectRoot "scripts\dev\instalar_modelos_reconhecimento_facial.py"
$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$python = if (Test-Path -LiteralPath $venvPython) { $venvPython } else { "python" }

& $python $installer
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao preparar modelos faciais e ONNX Runtime Web."
}

Write-Host "Reconhecimento facial online/offline preparado com hashes validados."
