#requires -version 5.1

[CmdletBinding()]
param(
    [string]$TrayStagingPath = "C:\Folha_ponto\runtime\tray-build-boot\FolhaPontoTray.exe"
)

$ErrorActionPreference = "Stop"
$FolhaRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$FluxoRoot = "C:\Fluxo de Caixa"
$TrayDestination = Join-Path $FolhaRoot "dist\FolhaPontoTray.exe"
$FolhaInstaller = Join-Path $PSScriptRoot "instalar_servico_windows.ps1"
$FluxoInstaller = Join-Path $FluxoRoot "scripts\instalar_servico_windows.ps1"

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Execute este configurador como Administrador."
    }
}

function Invoke-CheckedPowerShell {
    param(
        [string]$Path,
        [string[]]$ArgumentList = @()
    )
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Path @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao executar $Path. Codigo: $LASTEXITCODE"
    }
}

try {
    Assert-Administrator

    Get-Process -Name "FolhaPontoTray" -ErrorAction SilentlyContinue |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2

    if (Test-Path -LiteralPath $TrayStagingPath -PathType Leaf) {
        Copy-Item -LiteralPath $TrayStagingPath -Destination $TrayDestination -Force
    }

    Invoke-CheckedPowerShell -Path $FolhaInstaller
    Invoke-CheckedPowerShell -Path $FluxoInstaller

    & sc.exe config cloudflared start= auto depend= "FolhaPontoService/FluxoCaixaService" | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao configurar o inicio e as dependencias do cloudflared."
    }

    $cloudflare = Get-Service -Name "cloudflared" -ErrorAction Stop
    if ($cloudflare.Status -ne "Stopped") {
        Restart-Service -Name "cloudflared" -Force
    } else {
        Start-Service -Name "cloudflared"
    }

    foreach ($serviceName in @("FolhaPontoService", "FluxoCaixaService", "cloudflared")) {
        $service = Get-Service -Name $serviceName -ErrorAction Stop
        $service.WaitForStatus("Running", [TimeSpan]::FromSeconds(60))
    }

    Write-Host ""
    Write-Host "[OK] Servicos de boot configurados e iniciados."
} catch {
    Write-Host ""
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
