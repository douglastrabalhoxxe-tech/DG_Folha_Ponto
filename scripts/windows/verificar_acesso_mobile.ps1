param(
    [string]$BaseUrl = "http://127.0.0.1:5000",
    [string]$PublicUrl = ""
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BaseDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$CloudflaredConfig = Join-Path $BaseDir "config\cloudflared\config.yml"

function Write-Check {
    param(
        [string]$Label,
        [bool]$Ok,
        [string]$Detail = ""
    )

    $status = if ($Ok) { "OK" } else { "PENDENTE" }
    if ([string]::IsNullOrWhiteSpace($Detail)) {
        Write-Host "[$status] $Label"
    } else {
        Write-Host "[$status] $Label - $Detail"
    }
}

function Resolve-Cloudflared {
    $projectExecutable = Join-Path $BaseDir "tools\cloudflared\cloudflared.exe"
    if (Test-Path $projectExecutable) {
        return $projectExecutable
    }

    $command = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($command -and $command.Source) {
        return $command.Source
    }

    $candidates = @(
        "C:\Program Files\cloudflared\cloudflared.exe",
        "C:\Program Files (x86)\cloudflared\cloudflared.exe"
    )

    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            return $candidate
        }
    }

    return $null
}

function Get-ListeningPid {
    param([int]$Port)
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -eq $connection) {
        return $null
    }
    return [int]$connection.OwningProcess
}

function Invoke-Health {
    param([string]$Url)

    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$Url/health" -TimeoutSec 5
        return @{
            Ok = $response.StatusCode -eq 200
            Detail = "HTTP $($response.StatusCode) $($response.Content)"
        }
    } catch {
        return @{
            Ok = $false
            Detail = $_.Exception.Message
        }
    }
}

function Invoke-Login {
    param([string]$Url)

    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$Url/login" -TimeoutSec 8
        return @{
            Ok = $response.StatusCode -eq 200
            Detail = "HTTP $($response.StatusCode)"
        }
    } catch {
        return @{
            Ok = $false
            Detail = $_.Exception.Message
        }
    }
}

Write-Host "Verificacao de acesso mobile"
Write-Host "Base: $BaseDir"
Write-Host ""

$portPid = Get-ListeningPid -Port 5000
Write-Check -Label "Porta 5000 em escuta" -Ok ($null -ne $portPid) -Detail $(if ($portPid) { "PID $portPid" } else { "inicie FolhaPontoService pelo painel da bandeja" })

$lanRule = Get-NetFirewallRule -DisplayName "Alemaq Folha Ponto - Rede Local" -ErrorAction SilentlyContinue |
    Where-Object { $_.Enabled -eq "True" -and $_.Direction -eq "Inbound" -and $_.Action -eq "Allow" } |
    Select-Object -First 1
$lanRuleFilter = if ($lanRule) { $lanRule | Get-NetFirewallPortFilter } else { $null }
$lanRuleOk = $lanRuleFilter -and $lanRuleFilter.Protocol -eq "TCP" -and $lanRuleFilter.LocalPort -eq "5000"
Write-Check -Label "Firewall da rede local" -Ok $lanRuleOk -Detail $(if ($lanRuleOk) { "TCP 5000 liberada para a rede interna" } else { "execute scripts\\windows\\configurar_acesso_rede_local.ps1 como Administrador" })

$health = Invoke-Health -Url $BaseUrl
Write-Check -Label "Healthcheck local" -Ok $health.Ok -Detail $health.Detail

$login = Invoke-Login -Url $BaseUrl
Write-Check -Label "Login local" -Ok $login.Ok -Detail $login.Detail

$appService = Get-CimInstance Win32_Service -Filter "Name='FolhaPontoService'" -ErrorAction SilentlyContinue
$appServiceOk = $appService -and
    $appService.State -eq "Running" -and
    $appService.StartMode -eq "Auto" -and
    $appService.StartName -eq "LocalSystem" -and
    $appService.PathName -match '^"?D:\\'
$appServiceDetail = if ($appService) {
    "State=$($appService.State); StartMode=$($appService.StartMode); StartName=$($appService.StartName); Path=$($appService.PathName)"
} else {
    "servico nao instalado"
}
Write-Check -Label "Aplicacao automatica sem usuario logado" -Ok $appServiceOk -Detail $appServiceDetail

$cloudflared = Resolve-Cloudflared
if ($cloudflared) {
    $version = & $cloudflared --version 2>$null
    Write-Check -Label "cloudflared instalado" -Ok $true -Detail "$cloudflared ($version)"
} else {
    Write-Check -Label "cloudflared instalado" -Ok $false -Detail "instale com winget install --id Cloudflare.cloudflared --exact"
}

$configOk = Test-Path $CloudflaredConfig
$configDetail = if ($configOk) { $CloudflaredConfig } else { "configuracao definitiva ausente" }
Write-Check -Label "Config definitiva Cloudflare" -Ok $configOk -Detail $configDetail

$cloudService = Get-Service -Name "cloudflared" -ErrorAction SilentlyContinue
$cloudServiceOk = $cloudService -and $cloudService.Status -eq "Running"
Write-Check -Label "Servico cloudflared" -Ok $cloudServiceOk -Detail $(if ($cloudService) { $cloudService.Status } else { "servico nao instalado" })

if ($cloudService) {
    $cloudServiceConfig = Get-CimInstance Win32_Service -Filter "Name='cloudflared'" -ErrorAction SilentlyContinue
    $cloudAutoOk = $cloudServiceConfig -and $cloudServiceConfig.StartMode -eq "Auto" -and $cloudServiceConfig.StartName -eq "LocalSystem"
    $cloudAutoDetail = if ($cloudServiceConfig) {
        "StartMode=$($cloudServiceConfig.StartMode); StartName=$($cloudServiceConfig.StartName); DelayedAutoStart=$($cloudServiceConfig.DelayedAutoStart)"
    } else {
        "configuracao nao encontrada"
    }
    Write-Check -Label "Cloudflare sem usuario logado" -Ok $cloudAutoOk -Detail $cloudAutoDetail

    $failureConfig = (& sc.exe qfailure cloudflared 2>$null) -join "`n"
    $failureOk = $failureConfig -match "REINICIAR|RESTART"
    Write-Check -Label "Cloudflare acoes de falha" -Ok $failureOk -Detail $(if ($failureOk) { "restart configurado" } else { "acoes de falha nao confirmadas" })

    $failureFlagConfig = (& sc.exe qfailureflag cloudflared 2>$null) -join "`n"
    $failureFlagOk = $failureFlagConfig -match "VERDADEIRO|TRUE"
    Write-Check -Label "Cloudflare failureflag" -Ok $failureFlagOk -Detail $(if ($failureFlagOk) { "ativo" } else { "pendente; reinstale o servico cloudflared como Administrador" })
}

if (-not [string]::IsNullOrWhiteSpace($PublicUrl)) {
    $publicBase = $PublicUrl.TrimEnd("/")
    $publicHealth = Invoke-Health -Url $publicBase
    Write-Check -Label "Healthcheck publico" -Ok $publicHealth.Ok -Detail $publicHealth.Detail

    $publicLogin = Invoke-Login -Url $publicBase
    Write-Check -Label "Login publico" -Ok $publicLogin.Ok -Detail $publicLogin.Detail
}

Write-Host ""
Write-Host "Verificacao concluida. Os servicos automaticos devem iniciar sem login apos reiniciar o Windows."
