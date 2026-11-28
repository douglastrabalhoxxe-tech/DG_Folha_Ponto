# Executa as validacoes estaticas locais configuradas. Nao executa pytest, nao altera dados nem inicia servicos.
$ErrorActionPreference = 'Continue'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $root

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
if ($userPath) { $env:Path = "$userPath;$machinePath;$env:Path" }

$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) { throw '.venv ausente: crie e instale requirements-dev.txt antes de rodar este script.' }
$pyArgs = @('-m')

function Run-Step([string]$Name, [string]$Exe, [string[]]$CliArgs) {
    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    & $Exe @CliArgs 2>&1 | ForEach-Object { Write-Host $_ }
    Write-Host "exit=$LASTEXITCODE" -ForegroundColor DarkGray
}

Run-Step 'Ruff' $venvPython ($pyArgs + @('ruff', 'check', 'app.py', 'nucleo', 'modelos', 'servicos', 'rotas', 'tests'))
Run-Step 'Pyright' $venvPython ($pyArgs + @('pyright'))
Run-Step 'Bandit' $venvPython ($pyArgs + @('bandit', '-c', 'bandit.yml', '-r', 'app.py', 'nucleo', 'modelos', 'servicos', 'rotas', 'scripts'))
Run-Step 'pip-audit' $venvPython ($pyArgs + @('pip_audit', '-r', 'requirements.txt', '-r', 'requirements-dev.txt'))

$eslint = Join-Path $root 'node_modules\.bin\eslint.cmd'
if (Test-Path $eslint) { Run-Step 'ESLint' $eslint @('static', '--config', 'eslint.config.mjs') }

$pwsh = (Get-Command pwsh -ErrorAction SilentlyContinue).Source
if (-not $pwsh) {
    foreach ($candidate in @(
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\pwsh.exe'),
        'C:\Program Files\PowerShell\7\pwsh.exe'
    )) {
        if (Test-Path $candidate) { $pwsh = $candidate; break }
    }
}
if ($pwsh) {
    $psCmd = "Invoke-ScriptAnalyzer -Path '$root\scripts\windows' -Recurse -Settings '$root\PSScriptAnalyzerSettings.psd1' | Format-Table -AutoSize | Out-String -Width 200"
    Run-Step 'PSScriptAnalyzer' $pwsh @('-NoProfile', '-Command', $psCmd)
}
