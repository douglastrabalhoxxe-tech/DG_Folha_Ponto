<#
.SYNOPSIS
    Executa todas as verificações estáticas do projeto (Python + JavaScript).

.DESCRIPTION
    Roda, em ordem, no escopo principal e FALHA no primeiro diagnóstico:
      1. ruff check app.py nucleo modelos servicos rotas tests
      2. compileall -q app.py nucleo modelos servicos rotas tests
      3. python tools/audit_weak_asserts.py (catraca de assertions fracas)
      4. eslint static/js (quando Node/npm estiver disponível)

    Hardening (J-01/lote B): CmdletBinding(SupportsShouldProcess). Nenhuma
    cláusula `catch {}` vazia; qualquer falha é registrada e re-lançada.

.PARAMETER ProjectRoot
    Raiz do repositório. Padrão: diretório pai de scripts/dev.

.PARAMETER SkipJavaScript
    Pula a verificação ESLint (útil quando Node não está instalado).

.EXAMPLE
    ./scripts/dev/lint-all.ps1

.EXAMPLE
    ./scripts/dev/lint-all.ps1 -WhatIf
#>
[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'Low')]
param(
    [Parameter(Mandatory = $false)]
    [ValidateNotNullOrEmpty()]
    [string]$ProjectRoot,

    [Parameter(Mandatory = $false)]
    [switch]$SkipJavaScript
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..' '..')).Path
}

$python = Join-Path $ProjectRoot '.venv' 'Scripts' 'python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    # Ambiente POSIX / venv em bin/ ou Python do PATH.
    $unixPython = Join-Path $ProjectRoot '.venv' 'bin' 'python'
    if (Test-Path -LiteralPath $unixPython) {
        $python = $unixPython
    }
    else {
        $python = (Get-Command python -ErrorAction Stop).Source
    }
}

$ruff = Join-Path $ProjectRoot '.venv' 'Scripts' 'ruff.exe'
if (-not (Test-Path -LiteralPath $ruff)) {
    $unixRuff = Join-Path $ProjectRoot '.venv' 'bin' 'ruff'
    if (Test-Path -LiteralPath $unixRuff) {
        $ruff = $unixRuff
    }
    else {
        $ruff = (Get-Command ruff -ErrorAction Stop).Source
    }
}

$pythonScopes = @('app.py', 'nucleo', 'modelos', 'servicos', 'rotas', 'tests')

if ($PSCmdlet.ShouldProcess($ProjectRoot, 'Executar verificações estáticas (ruff, compileall, weak-asserts, eslint)')) {
    Push-Location -LiteralPath $ProjectRoot
    try {
        try {
            Write-Host '== ruff check =='
            & $ruff check @pythonScopes
            if ($LASTEXITCODE -ne 0) { throw "ruff check falhou (exit $LASTEXITCODE)" }

            Write-Host '== compileall =='
            & $python -m compileall -q @pythonScopes
            if ($LASTEXITCODE -ne 0) { throw "compileall falhou (exit $LASTEXITCODE)" }

            Write-Host '== catraca de assertions fracas =='
            & $python (Join-Path 'tools' 'audit_weak_asserts.py')
            if ($LASTEXITCODE -ne 0) { throw "audit_weak_asserts falhou (exit $LASTEXITCODE)" }

            if (-not $SkipJavaScript) {
                $npm = Get-Command npm -ErrorAction SilentlyContinue
                if ($null -eq $npm) {
                    Write-Warning 'npm não encontrado; pulando ESLint (nada silencioso: registrado aqui).'
                }
                else {
                    Write-Host '== eslint =='
                    & $npm.Source run lint:js:errors
                    if ($LASTEXITCODE -ne 0) { throw "eslint falhou (exit $LASTEXITCODE)" }
                }
            }
        }
        catch {
            Write-Error "lint-all falhou: $($_.Exception.Message)"
            throw
        }
    }
    finally {
        Pop-Location
    }
}

Write-Host 'lint-all: OK'
