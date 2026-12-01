#requires -version 5.1

param(
    [string]$BaseDir = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($BaseDir)) {
    $BaseDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
}

$ServiceName = "FolhaPontoService"
$VenvDir = Join-Path $BaseDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvConfig = Join-Path $VenvDir "pyvenv.cfg"
$PythonDir = Join-Path $BaseDir "tools\python"
$PythonExe = Join-Path $PythonDir "python.exe"
$WinSWDir = Join-Path $BaseDir "tools\winsw"
$WinSWExe = Join-Path $WinSWDir "FolhaPontoService.exe"
$WinSWConfig = Join-Path $WinSWDir "FolhaPontoService.xml"
$RuntimeDir = Join-Path $BaseDir "runtime"
$LanFirewallScript = Join-Path $ScriptDir "configurar_acesso_rede_local.ps1"
$WinSWUrl = "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe"
$WinSWSha256 = "05B82D46AD331CC16BDC00DE5C6332C1EF818DF8CEEFCD49C726553209B3A0DA"

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra este instalador como Administrador."
    }
}

function Ensure-Directory {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Get-VenvHome {
    if (-not (Test-Path -LiteralPath $VenvConfig)) {
        throw "Ambiente virtual nao encontrado: $VenvConfig"
    }

    $homeLine = Get-Content -LiteralPath $VenvConfig |
        Where-Object { $_ -match '^home\s*=\s*' } |
        Select-Object -First 1
    if (-not $homeLine) {
        throw "Entrada home ausente em $VenvConfig"
    }

    return ($homeLine -split '=', 2)[1].Trim()
}

function Install-PythonRuntimeOnD {
    $sourceDir = Get-VenvHome
    if (-not (Test-Path -LiteralPath (Join-Path $sourceDir "python.exe"))) {
        throw "Runtime de origem do Python nao encontrado: $sourceDir"
    }

    if (-not (Test-Path -LiteralPath $PythonExe)) {
        Write-Host "Copiando runtime do Python para $PythonDir..."
        Ensure-Directory $PythonDir
        & robocopy.exe $sourceDir $PythonDir /E /COPY:DAT /R:2 /W:2 /NFL /NDL /NJH /NJS | Out-Host
        if ($LASTEXITCODE -gt 7) {
            throw "Falha ao copiar o runtime do Python. Codigo robocopy: $LASTEXITCODE"
        }
    }

    $configLines = Get-Content -LiteralPath $VenvConfig | ForEach-Object {
        if ($_ -match '^home\s*=') {
            "home = $PythonDir"
        } elseif ($_ -match '^executable\s*=') {
            "executable = $PythonExe"
        } elseif ($_ -match '^command\s*=') {
            "command = $PythonExe -m venv --clear $VenvDir"
        } else {
            $_
        }
    }
    Set-Content -LiteralPath $VenvConfig -Value $configLines -Encoding ASCII

    & $VenvPython -c "import sys; print(sys.executable); print(sys.version)"
    if ($LASTEXITCODE -ne 0) {
        throw "O Python do ambiente virtual nao iniciou apos a migracao para D:."
    }
}

function Install-WinSW {
    Ensure-Directory $WinSWDir
    if (-not (Test-Path -LiteralPath $WinSWExe)) {
        Write-Host "Baixando wrapper do servico Windows para $WinSWDir..."
        . "$PSScriptRoot\lib\Invoke-VerifiedDownload.ps1"
        Invoke-VerifiedDownload -Uri $WinSWUrl -OutFile $WinSWExe -ExpectedSha256 $WinSWSha256
    }
}

function Write-WinSWConfig {
    $config = @"
<service>
  <id>$ServiceName</id>
  <name>Folha Ponto Web Service</name>
  <description>Servico Windows do sistema Folha_Ponto com inicializacao automatica.</description>
  <executable>$VenvPython</executable>
  <arguments>-u &quot;$ScriptDir\windows_service.py&quot; console</arguments>
  <workingdirectory>$BaseDir</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <stoptimeout>30sec</stoptimeout>
  <stopparentprocessfirst>true</stopparentprocessfirst>
  <logpath>$RuntimeDir</logpath>
  <log mode="roll-by-size">
    <sizeThreshold>10240</sizeThreshold>
    <keepFiles>8</keepFiles>
  </log>
  <onfailure action="restart" delay="5 sec" />
  <resetfailure>1 hour</resetfailure>
  <serviceaccount>
    <username>LocalSystem</username>
  </serviceaccount>
</service>
"@
    Set-Content -LiteralPath $WinSWConfig -Value $config -Encoding UTF8
}

function Remove-ExistingService {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param()

    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $service) {
        return
    }

    if ($PSCmdlet.ShouldProcess($ServiceName, 'Parar e remover o serviço Windows') -eq $false) {
        return
    }

    if ($service.Status -ne "Stopped") {
        & sc.exe stop $ServiceName | Out-Host
        $service.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(30))
    }

    & sc.exe delete $ServiceName | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao remover o servico antigo. Codigo: $LASTEXITCODE"
    }

    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if (-not (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue)) {
            return
        }
        Start-Sleep -Seconds 1
    }
    throw "O servico antigo nao foi removido dentro do tempo esperado."
}

function Wait-ApplicationReady {
    for ($attempt = 0; $attempt -lt 90; $attempt++) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:5000/health" -TimeoutSec 3
            if ($response.StatusCode -eq 200) {
                return
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    throw "O servico iniciou, mas a aplicacao nao respondeu em http://127.0.0.1:5000/health."
}

function Configure-LocalNetworkAccess {
    if (-not (Test-Path -LiteralPath $LanFirewallScript)) {
        throw "Configurador de acesso LAN nao encontrado: $LanFirewallScript"
    }

    & $LanFirewallScript -Port 5000 -Subnet "10.0.0.0/24"
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao configurar o acesso LAN pelo Firewall do Windows."
    }
}

function Show-DryRun {
    Write-Host "[DRY-RUN] Nenhuma conta, ACL, firewall, serviço ou arquivo será alterado."
    Write-Host "BaseDir: $BaseDir"
    Write-Host "Programa/runtime: $VenvDir / $RuntimeDir"
    Write-Host "Dados: $(Join-Path $BaseDir 'dados')"
    Write-Host "Configuração WinSW: $WinSWConfig"
    Write-Host "Conta planejada: LocalSystem (substituir por conta dedicada somente na SEC-036)"
    Write-Host "Rede planejada: porta 5000; regra LAN não será aplicada neste modo."
}

try {
    if ($DryRun) {
        Show-DryRun
        exit 0
    }
    Assert-Admin
    Ensure-Directory $RuntimeDir
    Configure-LocalNetworkAccess
    Install-PythonRuntimeOnD
    Install-WinSW
    Write-WinSWConfig

    & icacls.exe $RuntimeDir /grant "SYSTEM:(OI)(CI)M" /T | Out-Null
    & icacls.exe $VenvDir /grant "SYSTEM:(OI)(CI)RX" /T | Out-Null
    & icacls.exe (Join-Path $BaseDir "tools") /grant "SYSTEM:(OI)(CI)RX" /T | Out-Null

    Remove-ExistingService

    & $WinSWExe install | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao instalar $ServiceName. Codigo: $LASTEXITCODE"
    }

    & $WinSWExe start | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao iniciar $ServiceName. Codigo: $LASTEXITCODE"
    }

    Wait-ApplicationReady
    $service = Get-Service -Name $ServiceName -ErrorAction Stop
    if ($service.Status -ne "Running") {
        throw "A aplicacao respondeu, mas o servico esta em estado $($service.Status)."
    }

    if (Get-Service -Name "cloudflared" -ErrorAction SilentlyContinue) {
        & sc.exe config cloudflared depend= $ServiceName | Out-Host
        if ($LASTEXITCODE -ne 0) {
            throw "Falha ao definir a dependencia do cloudflared. Codigo: $LASTEXITCODE"
        }
    }

    Write-Host ""
    Write-Host "[OK] Servico Windows instalado e validado."
    Write-Host "Servico: $ServiceName"
    Write-Host "Conta:   LocalSystem"
    Write-Host "Python:  $PythonExe"
    Write-Host "Wrapper: $WinSWExe"
    Write-Host "Health:  http://127.0.0.1:5000/health"
    Write-Host "Rede LAN: http://10.0.0.199:5000"
} catch {
    Write-Host ""
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
