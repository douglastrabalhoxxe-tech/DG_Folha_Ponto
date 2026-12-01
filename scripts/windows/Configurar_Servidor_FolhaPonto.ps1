#requires -version 5.1

<#
Execute este arquivo no PowerShell como Administrador.
Ele configura somente a Folha Ponto para acesso local e online via Cloudflare Tunnel.

Parametros obrigatorios:
  -TunnelId    GUID do tunnel Cloudflare (obrigatorio)
  -Hostname    Host publico servido pelo tunnel (ex.: exemplo.com)

Exemplo:
  .\Configurar_Servidor_FolhaPonto.ps1 `
    -TunnelId "a1b2c3d4-0000-0000-0000-000000000000" `
    -Hostname "exemplo.com"
#>

param(
    [string]$TunnelId = "",
    [string]$TunnelName = "folha-ponto",
    [string]$Hostname = "example.com",
    [string]$LocalServiceUrl = "http://127.0.0.1:5001",
    [int]$LocalPort = 5001,
    [string]$LocalSubnet = "10.0.0.0/24",
    [string]$CloudflaredExe = "C:\Program Files (x86)\cloudflared\cloudflared.exe",
    [string]$ServiceName = "cloudflared",
    [string]$BaseDir = "C:\Folha_ponto"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($TunnelId)) {
    throw 'Informe -TunnelId: ele nao e versionado no repositorio.'
}

# =========================
# CONFIGURACOES PRINCIPAIS
# =========================
$ScriptDir = Join-Path $BaseDir "scripts\windows"
$LogDir = Join-Path $BaseDir "runtime\cloudflared"
$BackupDir = Join-Path $BaseDir "dados\backup"
$CloudflaredDir = "C:\Windows\System32\config\systemprofile\.cloudflared"
$UserCloudflaredDir = Join-Path $env:USERPROFILE ".cloudflared"
$CredentialFileName = "$TunnelId.json"
$ConfigFile = Join-Path $CloudflaredDir "config.yml"
$CloudflaredLog = Join-Path $LogDir "cloudflared.log"
$WatchdogScript = Join-Path $LogDir "Watchdog-FolhaPonto.ps1"
$TaskName = "Folha Ponto - Monitorar"

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Host "ERRO: execute este script como Administrador." -ForegroundColor Red
        Write-Host "Clique com o botao direito no PowerShell e escolha: Executar como administrador."
        pause
        exit 1
    }
}

function Ensure-Directory {
    param([string]$Path)
    if (-not (Test-Path $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Invoke-CmdChecked {
    param(
        [string]$Command,
        [string]$ErrorMessage
    )

    $output = & cmd.exe /d /c $Command 2>&1
    if ($output) {
        $output | ForEach-Object { Write-Host $_ }
    }

    if ($LASTEXITCODE -ne 0) {
        throw "$ErrorMessage Codigo: $LASTEXITCODE"
    }
}

function Stop-And-Remove-Service {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param()

    $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($svc -and $PSCmdlet.ShouldProcess($ServiceName, 'Parar e remover o serviço Windows') -eq $false) {
        return
    }

    if ($svc) {
        Write-Host "Parando servico antigo do cloudflared..."
        try {
            Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
        } catch {}

        Start-Sleep -Seconds 3

        Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

        Write-Host "Removendo servico antigo do cloudflared..."
        sc.exe delete $ServiceName | Out-Null
        Start-Sleep -Seconds 3
    }

    Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
}

function Configure-Cloudflared {
    if (-not (Test-Path $CloudflaredExe)) {
        throw "cloudflared.exe nao encontrado em: $CloudflaredExe"
    }

    Ensure-Directory $CloudflaredDir

    $sourceCredential = Join-Path $UserCloudflaredDir $CredentialFileName
    $targetCredential = Join-Path $CloudflaredDir $CredentialFileName

    if (-not (Test-Path $sourceCredential) -and -not (Test-Path $targetCredential)) {
        throw "Arquivo de credenciais nao encontrado: $sourceCredential"
    }

    if (Test-Path $sourceCredential) {
        Copy-Item $sourceCredential $targetCredential -Force
    }

    $config = @"
tunnel: $TunnelId
credentials-file: $targetCredential
logfile: $CloudflaredLog
loglevel: info

ingress:
  - hostname: $Hostname
    service: $LocalServiceUrl
  - service: http_status:404
"@

    Set-Content -Path $ConfigFile -Value $config -Encoding ASCII
    Write-Host "Arquivo config.yml criado em: $ConfigFile"

    Stop-And-Remove-Service

    Write-Host "Criando servico do Windows..."
    $createCommand = 'sc.exe create {0} binPath= "\"{1}\" tunnel --config \"{2}\" run {3}" start= auto DisplayName= "Cloudflared Tunnel - Folha Ponto"' -f $ServiceName, $CloudflaredExe, $ConfigFile, $TunnelName
    Invoke-CmdChecked -Command $createCommand -ErrorMessage "Falha ao criar o servico cloudflared."

    Start-Sleep -Seconds 2
    $createdService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $createdService) {
        throw "O servico cloudflared nao foi criado. Verifique se o PowerShell foi executado como Administrador."
    }

    Write-Host "Configurando inicio atrasado..."
    Invoke-CmdChecked -Command "sc.exe config $ServiceName start= delayed-auto" -ErrorMessage "Falha ao configurar inicio atrasado."

    Write-Host "Configurando reinicio automatico em caso de falha..."
    Invoke-CmdChecked -Command "sc.exe failure $ServiceName reset= 86400 actions= restart/5000/restart/5000/restart/5000" -ErrorMessage "Falha ao configurar reinicio automatico."
    Invoke-CmdChecked -Command "sc.exe failureflag $ServiceName 1" -ErrorMessage "Falha ao ativar reinicio em falhas sem travamento."

    Write-Host "Iniciando cloudflared..."
    Start-Service -Name $ServiceName
}

function Configure-Firewall {
    Write-Host "Configurando Firewall do Windows..."

    Get-NetFirewallRule -DisplayName "Folha Ponto - Rede Local" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Get-NetFirewallRule -DisplayName "Folha Ponto - Bloquear Publico" -ErrorAction SilentlyContinue | Remove-NetFirewallRule

    New-NetFirewallRule `
        -DisplayName "Folha Ponto - Rede Local" `
        -Direction Inbound `
        -Action Allow `
        -Protocol TCP `
        -LocalPort $LocalPort `
        -RemoteAddress $LocalSubnet `
        -Profile Domain,Private `
        | Out-Null

    New-NetFirewallRule `
        -DisplayName "Folha Ponto - Bloquear Publico" `
        -Direction Inbound `
        -Action Block `
        -Protocol TCP `
        -LocalPort $LocalPort `
        -Profile Public `
        | Out-Null
}

function Configure-Watchdog {
    Write-Host "Criando watchdog para monitorar a Folha Ponto..."

    $watchdog = @"
`$ErrorActionPreference = "SilentlyContinue"
`$log = "$LogDir\watchdog-folha-ponto.log"
`$date = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

function Write-Log(`$msg) {
    Add-Content -Path `$log -Value "`$date - `$msg"
}

`$cloud = Get-Service -Name "$ServiceName" -ErrorAction SilentlyContinue
if (`$cloud -and `$cloud.Status -ne "Running") {
    Write-Log "Cloudflared estava parado. Reiniciando."
    Restart-Service -Name "$ServiceName" -Force
}

try {
    `$response = Invoke-WebRequest -Uri "$LocalServiceUrl/login" -UseBasicParsing -TimeoutSec 10
    if (`$response.StatusCode -ge 200 -and `$response.StatusCode -lt 500) {
        Write-Log "Folha Ponto local respondeu com status `$(`$response.StatusCode)."
    } else {
        Write-Log "Folha Ponto local retornou status inesperado `$(`$response.StatusCode)."
    }
} catch {
    Write-Log "Falha ao acessar Folha Ponto local: `$(`$_.Exception.Message)"
}
"@

    Set-Content -Path $WatchdogScript -Value $watchdog -Encoding ASCII

    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$WatchdogScript`""
    $trigger = New-ScheduledTaskTrigger `
        -Once `
        -At (Get-Date).AddMinutes(1) `
        -RepetitionInterval (New-TimeSpan -Minutes 5) `
        -RepetitionDuration (New-TimeSpan -Days 3650)
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Description "Monitora Cloudflared e Folha Ponto a cada 5 minutos." | Out-Null
}

function Show-Summary {
    Write-Host ""
    Write-Host "==========================================" -ForegroundColor Green
    Write-Host "CONFIGURACAO CONCLUIDA" -ForegroundColor Green
    Write-Host "==========================================" -ForegroundColor Green
    Write-Host "Rede local:  $LocalServiceUrl/login"
    Write-Host "Online:      https://$Hostname"
    Write-Host "Logs:        $LogDir"
    Write-Host "Config:      $ConfigFile"
    Write-Host ""
    Write-Host "Status do servico:"
    sc.exe query $ServiceName
    Write-Host ""
    Write-Host "Tarefa agendada:"
    schtasks.exe /Query /TN "$TaskName"
    Write-Host ""
    Write-Host "IMPORTANTE: por enquanto somente a Folha Ponto foi configurada para acesso online."
    pause
}

try {
    Assert-Admin

    Ensure-Directory $BaseDir
    Ensure-Directory $LogDir
    Ensure-Directory $ScriptDir
    Ensure-Directory $BackupDir

    Configure-Cloudflared
    Configure-Firewall
    Configure-Watchdog
    Show-Summary
} catch {
    Write-Host ""
    Write-Host "ERRO NA CONFIGURACAO:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Envie esta tela para verificar o ponto exato da falha."
    pause
    exit 1
}
