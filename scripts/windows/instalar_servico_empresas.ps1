#requires -version 5.1
# Instala o painel de empresas e o servico que o mantem no ar com as empresas criadas nele.
# Nao altera nem reinicia o servico principal (FolhaPontoService).
#
#   .\instalar_servico_empresas.ps1              instala ou atualiza
#   .\instalar_servico_empresas.ps1 -ComSite     baixa tambem o Caddy (enderecos na internet)
#   .\instalar_servico_empresas.ps1 -Remover     remove o servico; as empresas ficam no disco

param(
    [switch]$ComSite,
    [switch]$Remover
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BaseDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$ServiceName = "FolhaPontoEmpresas"
$VenvPython = Join-Path $BaseDir ".venv\Scripts\python.exe"
$RuntimeDir = Join-Path $BaseDir "runtime"
$WinSWDir = Join-Path $BaseDir "tools\winsw"
$WinSWExe = Join-Path $WinSWDir "$ServiceName.exe"
$WinSWConfig = Join-Path $WinSWDir "$ServiceName.xml"
$WinSWUrl = "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe"
$WinSWSha256 = "05B82D46AD331CC16BDC00DE5C6332C1EF818DF8CEEFCD49C726553209B3A0DA"
$CaddyDir = Join-Path $BaseDir "tools\caddy"
$CaddyExe = Join-Path $CaddyDir "caddy.exe"
$CaddyUrl = "https://github.com/caddyserver/caddy/releases/download/v2.10.2/caddy_2.10.2_windows_amd64.zip"
$CaddySha256 = "9FD1EF9BE5D9B05852B66CCC25F96F23D8651BCAB20779861A745BDFFA273722"

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra este instalador como Administrador."
    }
}

function Install-Caddy {
    if (Test-Path -LiteralPath $CaddyExe) {
        return
    }
    New-Item -ItemType Directory -Path $CaddyDir -Force | Out-Null
    $zip = Join-Path $CaddyDir "caddy.zip"
    Invoke-VerifiedDownload -Uri $CaddyUrl -OutFile $zip -ExpectedSha256 $CaddySha256
    Expand-Archive -LiteralPath $zip -DestinationPath $CaddyDir -Force
    Remove-Item -LiteralPath $zip
}

function Remove-ExistingService {
    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $service) {
        return
    }
    if ($service.Status -ne "Stopped") {
        Stop-Service -Name $ServiceName
        $service.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(90))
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

function Write-WinSWConfig {
    $config = @"
<service>
  <id>$ServiceName</id>
  <name>Folha Ponto Empresas</name>
  <description>Mantem no ar o painel de empresas e as empresas criadas nele.</description>
  <executable>$VenvPython</executable>
  <arguments>-u &quot;$BaseDir\scripts\empresas.py&quot; servir</arguments>
  <workingdirectory>$BaseDir</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <stoptimeout>60sec</stoptimeout>
  <logpath>$RuntimeDir</logpath>
  <log mode="roll-by-size">
    <sizeThreshold>10240</sizeThreshold>
    <keepFiles>8</keepFiles>
  </log>
  <onfailure action="restart" delay="10 sec" />
  <resetfailure>1 hour</resetfailure>
  <serviceaccount>
    <username>LocalSystem</username>
  </serviceaccount>
</service>
"@
    Set-Content -LiteralPath $WinSWConfig -Value $config -Encoding UTF8
}

try {
    Assert-Admin
    if ($Remover) {
        Remove-ExistingService
        Write-Host "[OK] Servico removido. As pastas das empresas nao foram apagadas."
        exit 0
    }
    if (-not (Test-Path -LiteralPath $VenvPython)) {
        throw "Ambiente Python nao encontrado: $VenvPython"
    }
    . "$ScriptDir\lib\Invoke-VerifiedDownload.ps1"
    New-Item -ItemType Directory -Path $RuntimeDir, $WinSWDir -Force | Out-Null

    if ($ComSite) {
        Install-Caddy
    }
    # Na primeira vez cria o painel e mostra a senha provisoria; depois so mostra o endereco.
    & $VenvPython (Join-Path $BaseDir "scripts\empresas.py") painel | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Nao foi possivel instalar o painel de empresas."
    }
    # So mexe no servico que ja existe depois que o resto deu certo.
    Remove-ExistingService
    if (-not (Test-Path -LiteralPath $WinSWExe)) {
        Invoke-VerifiedDownload -Uri $WinSWUrl -OutFile $WinSWExe -ExpectedSha256 $WinSWSha256
    }
    Write-WinSWConfig
    & $WinSWExe install | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao instalar $ServiceName. Codigo: $LASTEXITCODE"
    }
    & $WinSWExe start | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao iniciar $ServiceName. Codigo: $LASTEXITCODE"
    }
    Write-Host "[OK] Servico instalado. Abra o painel no endereco acima para criar uma empresa."
    if ($ComSite) {
        Write-Host "No .env, preencha FOLHA_PONTO_EMPRESAS_DOMINIO e use:"
        Write-Host "FOLHA_PONTO_EMPRESAS_CADDY=$CaddyExe"
    }
} catch {
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
