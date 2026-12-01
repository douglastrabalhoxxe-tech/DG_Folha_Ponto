#requires -version 5.1

param(
    [string]$TunnelId = "",
    [string]$TunnelName = "folha-ponto",
    [string]$Hostname = "example.com",
    [string]$LocalServiceUrl = "http://127.0.0.1:5000",
    [string]$BaseDir = ""
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($BaseDir)) {
    $BaseDir = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
}

$ServiceName = "cloudflared"
$ProjectCloudflaredDir = Join-Path $BaseDir "config\cloudflared"
$ProjectConfigFile = Join-Path $ProjectCloudflaredDir "config.yml"
$ProjectBinDir = Join-Path $BaseDir "tools\cloudflared"
$ProjectCloudflaredExe = Join-Path $ProjectBinDir "cloudflared.exe"
$RuntimeLogDir = Join-Path $BaseDir "runtime\cloudflared"
$CloudflaredLog = Join-Path $RuntimeLogDir "cloudflared.log"

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra este script como Administrador. O servico precisa ser criado no Windows como LocalSystem."
    }
}

function Ensure-Directory {
    param([string]$Path)
    if (-not (Test-Path $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Resolve-Cloudflared {
    if (Test-Path $ProjectCloudflaredExe) {
        return $ProjectCloudflaredExe
    }

    $command = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($command -and $command.Source -and (Test-Path $command.Source)) {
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

    throw "cloudflared.exe nao encontrado. Instale com: winget install --id Cloudflare.cloudflared --exact"
}

function Install-ProjectCloudflaredExecutable {
    param([string]$Source)

    Ensure-Directory $ProjectBinDir
    $sourcePath = (Resolve-Path $Source).Path
    if ($sourcePath -ne $ProjectCloudflaredExe) {
        Copy-Item -LiteralPath $sourcePath -Destination $ProjectCloudflaredExe -Force
    }

    return $ProjectCloudflaredExe
}

function Read-ProjectConfigValue {
    param(
        [string]$Name,
        [string]$Pattern
    )

    if (-not (Test-Path $ProjectConfigFile)) {
        return ""
    }

    $match = Select-String -Path $ProjectConfigFile -Pattern $Pattern -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($match -and $match.Matches.Count -gt 0) {
        $value = $match.Matches[0].Groups[$Name].Value.Trim()
        if ($value -and $value -notmatch "COLE_AQUI") {
            return $value
        }
    }

    return ""
}

function Import-DefaultsFromProjectConfig {
    if ([string]::IsNullOrWhiteSpace($script:TunnelId)) {
        $script:TunnelId = Read-ProjectConfigValue -Name "value" -Pattern '^\s*tunnel:\s*(?<value>.+?)\s*$'
    }

    if ([string]::IsNullOrWhiteSpace($script:Hostname)) {
        $script:Hostname = Read-ProjectConfigValue -Name "value" -Pattern '^\s*-\s*hostname:\s*(?<value>.+?)\s*$'
    }

    if ([string]::IsNullOrWhiteSpace($script:LocalServiceUrl)) {
        $script:LocalServiceUrl = Read-ProjectConfigValue -Name "value" -Pattern '^\s*service:\s*(?<value>http://.+?)\s*$'
    }
}

function Copy-CredentialsToProject {
    $credentialFileName = "$TunnelId.json"
    $targetCredential = Join-Path $ProjectCloudflaredDir $credentialFileName
    $sourceCandidates = @(
        (Join-Path $ProjectCloudflaredDir $credentialFileName),
        (Join-Path $env:USERPROFILE ".cloudflared\$credentialFileName"),
        (Join-Path $env:WINDIR "System32\config\systemprofile\.cloudflared\$credentialFileName")
    )

    $sourceCredential = $sourceCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ([string]::IsNullOrWhiteSpace($sourceCredential)) {
        throw "Credencial do tunnel nao encontrada. Esperado: $credentialFileName em .cloudflared, config\cloudflared ou perfil SYSTEM."
    }

    if ((Resolve-Path $sourceCredential).Path -ne (Resolve-Path $targetCredential -ErrorAction SilentlyContinue).Path) {
        Copy-Item -LiteralPath $sourceCredential -Destination $targetCredential -Force
    }

    # PS-01: a credencial do túnel fica restrita a SYSTEM e Administrators.
    Set-RestrictedAcl -Path $targetCredential

    return $targetCredential
}

function Set-RestrictedAcl {
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(Mandatory = $true)][string]$Path)

    $acl = Get-Acl -LiteralPath $Path
    $acl.SetAccessRuleProtection($true, $false)                    # corta herança
    foreach ($rule in @($acl.Access)) { [void]$acl.RemoveAccessRule($rule) }
    # ADAPTAR: inclua a conta sob a qual o serviço do cloudflared executa, se não for SYSTEM
    foreach ($id in 'NT AUTHORITY\SYSTEM', 'BUILTIN\Administrators') {
        $ace = New-Object System.Security.AccessControl.FileSystemAccessRule($id, 'FullControl', 'Allow')
        $acl.AddAccessRule($ace)
    }
    if ($PSCmdlet.ShouldProcess($Path, 'Restringir ACL a SYSTEM e Administrators')) {
        Set-Acl -LiteralPath $Path -AclObject $acl
    }
}

function Write-ProjectCloudflaredConfig {
    param([string]$CredentialFile)

    $config = @"
tunnel: $TunnelId
credentials-file: $CredentialFile
logfile: $CloudflaredLog
loglevel: info

ingress:
  - hostname: $Hostname
    service: $LocalServiceUrl
    originRequest:
      connectTimeout: 30s
      noTLSVerify: false
  - service: http_status:404
"@

    Set-Content -Path $ProjectConfigFile -Value $config -Encoding ASCII
}

function Invoke-ServiceCommand {
    param(
        [string[]]$Arguments,
        [string]$ErrorMessage
    )

    $output = & sc.exe @Arguments 2>&1
    if ($output) {
        $output | ForEach-Object { Write-Host $_ }
    }
    if ($LASTEXITCODE -ne 0) {
        throw "$ErrorMessage Codigo: $LASTEXITCODE"
    }
}

function Remove-ExistingService {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param()

    $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if (-not $service) {
        return
    }

    if ($PSCmdlet.ShouldProcess($ServiceName, 'Parar e remover o serviço cloudflared') -eq $false) {
        return
    }

    Write-Host "Parando servico antigo do cloudflared..."
    Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

    Write-Host "Removendo servico antigo do cloudflared..."
    Invoke-ServiceCommand -Arguments @("delete", $ServiceName) -ErrorMessage "Falha ao remover o servico cloudflared."
    Start-Sleep -Seconds 2
}

function Install-CloudflaredService {
    param([string]$CloudflaredExe)

    $binPath = ('"{0}" tunnel --config "{1}" run {2}' -f $CloudflaredExe, $ProjectConfigFile, $TunnelName)

    Write-Host "Criando servico cloudflared como LocalSystem..."
    Invoke-ServiceCommand `
        -Arguments @("create", $ServiceName, "binPath=", $binPath, "start=", "auto", "DisplayName=", "Cloudflared Tunnel - Folha Ponto") `
        -ErrorMessage "Falha ao criar o servico cloudflared."

    Invoke-ServiceCommand -Arguments @("description", $ServiceName, "Cloudflare Tunnel do Folha Ponto com inicializacao automatica sem usuario logado.") -ErrorMessage "Falha ao definir descricao do servico."
    Invoke-ServiceCommand -Arguments @("config", $ServiceName, "start=", "delayed-auto") -ErrorMessage "Falha ao configurar inicio atrasado."
    Invoke-ServiceCommand -Arguments @("failure", $ServiceName, "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/5000") -ErrorMessage "Falha ao configurar reinicio automatico."
    Invoke-ServiceCommand -Arguments @("failureflag", $ServiceName, "1") -ErrorMessage "Falha ao ativar reinicio em falhas sem travamento."

    if (Get-Service -Name "FolhaPontoService" -ErrorAction SilentlyContinue) {
        Invoke-ServiceCommand -Arguments @("config", $ServiceName, "depend=", "FolhaPontoService") -ErrorMessage "Falha ao definir dependencia do servico da aplicacao."
    }
}

function Show-Summary {
    Write-Host ""
    Write-Host "Cloudflare Tunnel configurado como servico Windows."
    Write-Host "Servico:        $ServiceName"
    Write-Host "Conta:          LocalSystem"
    Write-Host "Inicio:         delayed-auto"
    Write-Host "Executavel:     $ProjectCloudflaredExe"
    Write-Host "Config:         $ProjectConfigFile"
    Write-Host "URL local:      $LocalServiceUrl"
    Write-Host "URL publica:    https://$Hostname"
    Write-Host ""
    sc.exe qc $ServiceName
    sc.exe qfailure $ServiceName
    sc.exe qfailureflag $ServiceName
}

try {
    Assert-Admin
    Import-DefaultsFromProjectConfig

    if ([string]::IsNullOrWhiteSpace($TunnelId)) {
        throw "TunnelId nao definido. Informe -TunnelId ou configure config\cloudflared\config.yml."
    }
    if ([string]::IsNullOrWhiteSpace($Hostname)) {
        throw "Hostname nao definido. Informe -Hostname ou configure config\cloudflared\config.yml."
    }
    if ([string]::IsNullOrWhiteSpace($LocalServiceUrl)) {
        throw "LocalServiceUrl nao definido."
    }

    Ensure-Directory $ProjectCloudflaredDir
    Ensure-Directory $ProjectBinDir
    Ensure-Directory $RuntimeLogDir
    & icacls.exe $RuntimeLogDir /grant "SYSTEM:(OI)(CI)M" /T | Out-Null
    & icacls.exe $ProjectCloudflaredDir /grant "SYSTEM:(OI)(CI)RX" /T | Out-Null
    & icacls.exe $ProjectBinDir /grant "SYSTEM:(OI)(CI)RX" /T | Out-Null

    $cloudflaredSource = Resolve-Cloudflared
    $cloudflaredExe = Install-ProjectCloudflaredExecutable -Source $cloudflaredSource
    $credentialFile = Copy-CredentialsToProject
    Write-ProjectCloudflaredConfig -CredentialFile $credentialFile

    Remove-ExistingService
    Install-CloudflaredService -CloudflaredExe $cloudflaredExe

    Write-Host "Iniciando servico cloudflared..."
    Start-Service -Name $ServiceName
    Start-Sleep -Seconds 5

    $service = Get-Service -Name $ServiceName -ErrorAction Stop
    if ($service.Status -ne "Running") {
        throw "O servico cloudflared foi criado, mas nao ficou em execucao. Status: $($service.Status)"
    }

    Show-Summary
} catch {
    Write-Host ""
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
