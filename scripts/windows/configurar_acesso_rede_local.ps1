#requires -version 5.1

<#
Configura o Firewall do Windows para permitir que dispositivos da rede interna
acessem o Folha Ponto sem expor a porta do sistema em redes publicas.
#>

param(
    [ValidateRange(1, 65535)]
    [int]$Port = 5000,

    [ValidatePattern('^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$')]
    [string]$Subnet = "10.0.0.0/24"
)

$ErrorActionPreference = "Stop"

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra o PowerShell como Administrador para configurar o acesso pela rede local."
    }
}

Assert-Admin

$allowRuleName = "Alemaq Folha Ponto - Rede Local"
$blockRuleName = "Alemaq Folha Ponto - Bloquear Publico"

# Remove apenas as regras que este sistema controla, para atualizar porta e
# sub-rede sem acumular regras conflitantes.
Get-NetFirewallRule -DisplayName $allowRuleName -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule
Get-NetFirewallRule -DisplayName $blockRuleName -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule

New-NetFirewallRule `
    -DisplayName $allowRuleName `
    -Description "Permite acesso interno ao Folha Ponto na porta TCP $Port." `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $Port `
    -RemoteAddress $Subnet `
    -Profile Domain,Private | Out-Null

New-NetFirewallRule `
    -DisplayName $blockRuleName `
    -Description "Impede exposicao do Folha Ponto em redes publicas." `
    -Direction Inbound `
    -Action Block `
    -Protocol TCP `
    -LocalPort $Port `
    -Profile Public | Out-Null

Write-Host "[OK] Acesso LAN liberado para $Subnet na porta TCP $Port." -ForegroundColor Green
