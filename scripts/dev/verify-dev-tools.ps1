<#
.SYNOPSIS
    Verifica que as ferramentas de desenvolvimento exigidas estão presentes.

.DESCRIPTION
    Confere Python, o virtualenv, Ruff, pytest, Node (opcional), npm (opcional),
    Git e PowerShell. FALHA (exit != 0) se algo obrigatório estiver ausente;
    nunca engole erros com `catch {}`.

    Hardening (lote B): CmdletBinding(SupportsShouldProcess). Somente leitura.

.PARAMETER ProjectRoot
    Raiz do repositório. Padrão: diretório pai de scripts/dev.

.PARAMETER RequireJavaScript
    Exige Node + npm (falha se ausente). Padrão: só avisa.

.EXAMPLE
    ./scripts/dev/verify-dev-tools.ps1

.EXAMPLE
    ./scripts/dev/verify-dev-tools.ps1 -RequireJavaScript -WhatIf
#>
[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'Low')]
param(
    [Parameter(Mandatory = $false)]
    [ValidateNotNullOrEmpty()]
    [string]$ProjectRoot,

    [Parameter(Mandatory = $false)]
    [switch]$RequireJavaScript
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..' '..')).Path
}

function Assert-Command {
    param([string]$Name, [switch]$Required)
    try {
        $cmd = Get-Command $Name -ErrorAction Stop
        $version = ''
        try { $version = (& $cmd.Source --version 2>&1 | Out-String).Trim() }
        catch { $version = '(versão indisponível)'; Write-Verbose "não foi possível obter versão de $Name" }
        Write-Host ("ok   {0,-10} {1}" -f $Name, $version)
        return $true
    }
    catch {
        if ($Required) {
            Write-Error "ferramenta obrigatória ausente: $Name"
            throw
        }
        Write-Warning "ferramenta opcional ausente: $Name"
        return $false
    }
}

if ($PSCmdlet.ShouldProcess($ProjectRoot, 'Verificar ferramentas de desenvolvimento')) {
    $python = Join-Path $ProjectRoot '.venv' 'Scripts' 'python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        $unixPython = Join-Path $ProjectRoot '.venv' 'bin' 'python'
        $python = if (Test-Path -LiteralPath $unixPython) { $unixPython } else { (Get-Command python -ErrorAction Stop).Source }
    }

    try {
        Write-Host '== Python =='
        & $python --version
        if ($LASTEXITCODE -ne 0) { throw "python --version falhou (exit $LASTEXITCODE)" }

        Write-Host '== virtualenv =='
        $venvRoot = Split-Path -Parent (Split-Path -Parent $python)
        Write-Host ("ok   venv      {0}" -f $venvRoot)

        Write-Host '== pytest =='
        & $python -m pytest --version
        if ($LASTEXITCODE -ne 0) { throw "pytest ausente (exit $LASTEXITCODE)" }

        Write-Host '== ruff =='
        & $python -m ruff --version
        if ($LASTEXITCODE -ne 0) { throw "ruff ausente (exit $LASTEXITCODE)" }
    }
    catch {
        Write-Error "verify-dev-tools falhou: $($_.Exception.Message)"
        throw
    }

    Write-Host '== Git =='
    [void](Assert-Command -Name 'git' -Required)

    Write-Host '== PowerShell =='
    Write-Host ("ok   pwsh      {0}" -f $PSVersionTable.PSVersion.ToString())

    Write-Host '== Node/npm =='
    $hasNode = Assert-Command -Name 'node' -Required:$RequireJavaScript
    $hasNpm = Assert-Command -Name 'npm' -Required:$RequireJavaScript
    if (-not ($hasNode -and $hasNpm)) {
        Write-Warning 'Node/npm indisponíveis; verificações JS serão puladas (não silencioso).'
    }
}

Write-Host 'verify-dev-tools: OK'
