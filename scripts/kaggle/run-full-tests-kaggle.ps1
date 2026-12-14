<# 
.SYNOPSIS
    Dispara a bateria completa de testes no Kaggle (kernel dg-folha-ponto-tests).
    Usa o runner local só para orquestração (publicar/acompanhar); a suíte pesada
    roda no kernel do Kaggle (grátis, mais CPU/RAM/disco).

.DESCRIPTION
    - Empacota o commit atual (sem segredos/dados) e publica/atualiza o dataset
      e kernel privados no Kaggle.
    - Por padrão AGUARDA o kernel terminar, baixa artefatos e valida cobertura 100%.
    - Com -NoWait: só dispara e imprime o link para acompanhar no site.
    - Artefatos baixados para $env:TEMP\dgfp-kaggle\artifacts:
        summary.json, pytest.xml, coverage.json, logs/*.log

.PARAMETER NoWait
    Só dispara o kernel; não aguarda nem valida cobertura. Útil para filas longas.

.PARAMETER SkipDatasetPush
    Reaproveita a versão atual do dataset (mais rápido).

.PARAMETER SkipKernelPush
    Não reenvia o kernel; só acompanha/baixa artefatos da execução anterior.

.PARAMETER Timeout
    Tempo máximo de espera em segundos (padrão: 27000 = 7.5h).

.PARAMETER PollInterval
    Intervalo de polling em segundos (padrão: 60).

.EXAMPLE
    .\scripts\kaggle\run-full-tests-kaggle.ps1
    # Dispara, aguarda, valida cobertura 100%

.EXAMPLE
    .\scripts\kaggle\run-full-tests-kaggle.ps1 -NoWait
    # Só dispara; você confere depois no site ou roda de novo sem -NoWait

.EXAMPLE
    .\scripts\kaggle\run-full-tests-kaggle.ps1 -SkipDatasetPush -Timeout 36000
    # Reaproveita dataset, timeout 10h

.NOTES
    Requer:
    - Kaggle CLI 2.2.5 instalado e autenticado (token em %USERPROFILE%\.kaggle\access_token
      ou variável de usuário KAGGLE_API_TOKEN).
    - Secret KAGGLE_API_TOKEN no repositório (para workflow_dispatch), mas o script
      local usa a credencial da máquina.
    - Não versiona token; não envia dados reais.
#>

[CmdletBinding()]
param(
    [switch] $NoWait,
    [switch] $SkipDatasetPush,
    [switch] $SkipKernelPush,
    [int] $Timeout = 27000,
    [int] $PollInterval = 60
)

$ErrorActionPreference = "Stop"

# Token Kaggle: prioriza variável de processo, cai para variável de usuário
if (-not $env:KAGGLE_API_TOKEN) {
    $userToken = [System.Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN', 'User')
    if ($userToken) { $env:KAGGLE_API_TOKEN = $userToken }
}
if (-not $env:KAGGLE_API_TOKEN) {
    Write-Error "KAGGLE_API_TOKEN não encontrado no processo nem na variável de usuário. Configure em %USERPROFILE%\.kaggle\access_token ou \$env:KAGGLE_API_TOKEN."
    exit 1
}

$repoRoot = (git rev-parse --show-toplevel 2>$null).Trim()
if (-not $repoRoot) { $repoRoot = $PSScriptRoot | Split-Path -Parent | Split-Path -Parent }
$scriptPath = Join-Path $repoRoot "scripts\kaggle\push_cloud_tests.py"
if (-not (Test-Path $scriptPath)) {
    Write-Error "Script não encontrado: $scriptPath"
    exit 1
}

$args = @(
    "--work-dir", "$env:TEMP\dgfp-kaggle",
    "--timeout", $Timeout.ToString(),
    "--poll-interval", $PollInterval.ToString()
)
if ($NoWait) { $args += "--no-wait" }
if ($SkipDatasetPush) { $args += "--skip-dataset-push" }
if ($SkipKernelPush) { $args += "--skip-kernel-push" }

Write-Host "=== DG Folha Ponto — Bateria completa no Kaggle ===" -ForegroundColor Cyan
Write-Host "Repo:   $repoRoot"
Write-Host "Script: $scriptPath"
Write-Host "Args:   $($args -join ' ')"
Write-Host ""

$exitCode = & python $scriptPath @args
if ($exitCode -ne 0) {
    Write-Error "Execução falhou (exit $exitCode). Veja logs em $env:TEMP\dgfp-kaggle\artifacts\logs\"
    exit $exitCode
}

$summary = Join-Path $env:TEMP "dgfp-kaggle\artifacts\summary.json"
if (Test-Path $summary) {
    Write-Host ""; Write-Host "=== Resumo (summary.json) ===" -ForegroundColor Green
    Get-Content $summary -Raw | ConvertFrom-Json | Select-Object all_ok, failed_steps, elapsed_seconds | Format-List
}
Write-Host "`nArtefatos em: $env:TEMP\dgfp-kaggle\artifacts" -ForegroundColor Cyan