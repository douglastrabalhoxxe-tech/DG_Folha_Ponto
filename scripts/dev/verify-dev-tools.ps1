# Verifica as ferramentas de desenvolvimento instaladas. Somente leitura: nao altera dados, servicos ou deploy.
$ErrorActionPreference = 'Continue'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $root

# Winget altera o PATH do usuario/machine; processos ja iniciados podem nao ver as mudancas.
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
if ($userPath) { $env:Path = "$userPath;$machinePath;$env:Path" }

if (-not $env:JAVA_HOME) {
    $jdk = Get-ChildItem 'C:\Program Files\Eclipse Adoptium' -Directory -Filter 'jdk-*' -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($jdk) { $env:JAVA_HOME = $jdk.FullName }
}
if ($env:JAVA_HOME) { $env:Path = "$env:JAVA_HOME\bin;$env:Path" }

function Show-Version([string]$Name, [string]$Exe, [string[]]$CliArgs) {
    Write-Host "=== $Name ===" -ForegroundColor Cyan
    $cmd = Get-Command $Exe -ErrorAction SilentlyContinue
    if (-not $cmd) {
        Write-Host "NAO ENCONTRADO: $Exe" -ForegroundColor Red
        return
    }
    try {
        & $cmd.Source @CliArgs 2>&1 | Select-Object -First 8 | ForEach-Object { Write-Host $_ }
    } catch {
        Write-Host "FALHA: $_" -ForegroundColor Red
    }
}

$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host "AVISO: .venv ausente. Crie com: py -3.12 -m venv .venv" -ForegroundColor Yellow
}

Show-Version 'Python' 'python' @('--version')
Show-Version 'Node.js' 'node' @('--version')
Show-Version 'npm' 'npm.cmd' @('--version')
Show-Version 'Java' 'java' @('-version')
Show-Version 'SQLite CLI' 'sqlite3' @('--version')
Show-Version 'PowerShell 7' 'pwsh' @('-NoProfile', '-Command', '$PSVersionTable.PSVersion.ToString()')
if (Test-Path $venvPython) {
    Show-Version 'Pyright' $venvPython @('-m', 'pyright', '--version')
    Show-Version 'Bandit' $venvPython @('-m', 'bandit', '--version')
    Show-Version 'pip-audit' $venvPython @('-m', 'pip_audit', '--version')
}
if (Test-Path (Join-Path $root 'node_modules\.bin\eslint.cmd')) {
    Show-Version 'ESLint' (Join-Path $root 'node_modules\.bin\eslint.cmd') @('--version')
}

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
    Write-Host '=== PSScriptAnalyzer ===' -ForegroundColor Cyan
    & $pwsh -NoProfile -Command 'Import-Module PSScriptAnalyzer -ErrorAction Stop; Write-Output (Get-Module PSScriptAnalyzer).Version.ToString()' 2>&1 |
        ForEach-Object { Write-Host $_ }
} else {
    Write-Host 'NAO ENCONTRADO: pwsh (PowerShell 7). Instale com: winget install --id Microsoft.PowerShell --exact --scope user' -ForegroundColor Red
}

foreach ($project in @('android\folha-ponto-apk', 'android\folha-ponto-terminal-apk')) {
    Write-Host "=== Gradle wrapper: $project ===" -ForegroundColor Cyan
    Push-Location (Join-Path $root $project)
    try {
        & cmd.exe /c 'gradlew.bat --version' 2>&1 | Select-Object -First 14 | ForEach-Object { Write-Host $_ }
    } finally {
        Pop-Location
    }
}
