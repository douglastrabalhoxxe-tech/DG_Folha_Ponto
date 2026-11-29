#Requires -Version 5.1
<#
.SYNOPSIS
    Deploy completo do DG Folha Ponto no Kiri Desktop (Kubernetes local).
.DESCRIPTION
    1. Build da imagem Docker
    2. Carrega a imagem no cluster do Kiri
    3. Instala/atualiza o Helm chart
    4. (Opcional) Ativa Tailscale Funnel para HTTPS público em https://ponto.<tailnet>.ts.net
.PARAMETER Tailnet
    Nome da sua tailnet Tailscale (ex: abc123). O endereço final será https://ponto.<tailnet>.ts.net
.EXAMPLE
    .\scripts\deploy-kiri.ps1 -Tailnet "abc123"
#>
param(
    [Parameter(Mandatory=$true)]
    [string]$Tailnet,

    [string]$Namespace = "folha-ponto",
    [string]$Release = "folha-ponto",
    [string]$ImageTag = "latest"
)

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

$image = "folha-ponto:$ImageTag"
$hostFinal = "ponto.$Tailnet.ts.net"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Deploy DG Folha Ponto no Kiri Desktop" -ForegroundColor Cyan
Write-Host " Endereco final: https://$hostFinal" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# 1. Build da imagem
Write-Host "`n[1/4] Build da imagem Docker..." -ForegroundColor Yellow
& docker build -t $image .
if ($LASTEXITCODE -ne 0) { throw "Falha no build da imagem" }

# 2. Carrega no cluster do Kiri (detecta kind/minikube/colima automaticamente)
Write-Host "`n[2/4] Carregando imagem no cluster Kiri..." -ForegroundColor Yellow
$loaded = $false
if (Get-Command kind -ErrorAction SilentlyContinue) {
    & kind load docker-image $image 2>$null
    if ($LASTEXITCODE -eq 0) { $loaded = $true; Write-Host "  -> kind" }
}
if (-not $loaded -and (Get-Command minikube -ErrorAction SilentlyContinue)) {
    & minikube image load $image 2>$null
    if ($LASTEXITCODE -eq 0) { $loaded = $true; Write-Host "  -> minikube" }
}
if (-not $loaded) {
    # Kiri com Docker integrado: a imagem já está disponível localmente
    Write-Host "  -> usando imagem local do Docker (Kiri integrado)"
}

# 3. Helm install/upgrade
Write-Host "`n[3/4] Instalando Helm chart no namespace '$Namespace'..." -ForegroundColor Yellow
& helm upgrade --install $Release "$root/helm/folha-ponto" `
    --namespace $Namespace --create-namespace `
    --set image.repository=folha-ponto `
    --set image.tag=$ImageTag `
    --set image.pullPolicy=Never `
    --set ingress.hosts[0].host=$hostFinal `
    --set ingress.tls[0].hosts[0]=$hostFinal `
    --set ingress.tls[0].secretName=ponto-tls `
    --wait --timeout 10m
if ($LASTEXITCODE -ne 0) { throw "Falha no deploy do Helm" }

# 4. Status
Write-Host "`n[4/4] Verificando status..." -ForegroundColor Yellow
& kubectl get pods -n $Namespace
& kubectl get svc -n $Namespace
& kubectl get ingress -n $Namespace

Write-Host "`n========================================" -ForegroundColor Green
Write-Host " DEPLOY CONCLUIDO" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
Write-Host "Acesse local:  http://localhost:5000 (kubectl port-forward)"
Write-Host "Acesse via Tailscale (apos ativar o Funnel):"
Write-Host "  https://$hostFinal"
Write-Host ""
Write-Host "Para ativar o HTTPS publico no Tailscale (rode logado na sua conta):"
Write-Host "  tailscale funnel --bg 443"
Write-Host "  (ou ative o Funnel pelo painel admin.tailscale.com na maquina do Kiri)"