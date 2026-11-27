#requires -version 5.1
<#
Garante um unico processo Python por script no DG Folha Ponto.

O Python 3.14 cria .venv\Scripts\python.exe como um "redirector"
(venvlauncher.exe). Cada execucao inicia o interpretador base em
tools\python\python.exe como um segundo processo. Como o servico Windows
inicia o supervisor e a aplicacao por esse caminho, o gerenciador de
tarefas mostrava quatro processos python.exe vindos de dois diretorios.

Este helper copia o interpretador real e as DLLs de runtime do diretorio
"home" do pyvenv.cfg para .venv\Scripts, de modo que .venv\Scripts\python.exe
seja a unica origem dos processos. Nao altera pyvenv.cfg, site-packages,
dependencias, dados ou regras de negocio.
#>

function Get-VenvHomeDirectory {
    param([Parameter(Mandatory = $true)][string]$VenvDir)

    $configPath = Join-Path $VenvDir "pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
        throw "pyvenv.cfg nao encontrado em $VenvDir"
    }

    $homeLine = Get-Content -LiteralPath $configPath |
        Where-Object { $_ -match '^\s*home\s*=\s*' } |
        Select-Object -First 1
    if (-not $homeLine) {
        throw "Entrada home ausente em $configPath"
    }

    $homeDir = ($homeLine -split '=', 2)[1].Trim()
    if (-not (Test-Path -LiteralPath (Join-Path $homeDir "python.exe") -PathType Leaf)) {
        throw "Runtime base do Python nao encontrado em $homeDir"
    }
    return $homeDir
}

function Test-VenvPythonRedirector {
    param([Parameter(Mandatory = $true)][string]$PythonExe)

    if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
        return $false
    }
    $info = (Get-Item -LiteralPath $PythonExe).VersionInfo
    return ($info.InternalName -eq 'Python Launcher') -or ($info.OriginalFilename -eq 'py.exe')
}

function Install-VenvRuntimeFiles {
    param(
        [Parameter(Mandatory = $true)][string]$SourceDir,
        [Parameter(Mandatory = $true)][string]$DestinationDir
    )

    $candidates = @()
    foreach ($name in @('python.exe', 'pythonw.exe')) {
        $path = Join-Path $SourceDir $name
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $candidates += $path
        }
    }
    foreach ($pattern in @('python*.dll', 'vcruntime*.dll')) {
        $candidates += Get-ChildItem -LiteralPath $SourceDir -Filter $pattern -File -ErrorAction SilentlyContinue |
            ForEach-Object { $_.FullName }
    }

    foreach ($source in ($candidates | Sort-Object -Unique)) {
        $destination = Join-Path $DestinationDir (Split-Path -Leaf $source)
        $same = $false
        if (Test-Path -LiteralPath $destination -PathType Leaf) {
            $same = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -eq
                (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
        }
        if (-not $same) {
            Copy-Item -LiteralPath $source -Destination $destination -Force
        }
    }
}

function Enable-SingleProcessVenvPython {
    <#
    Sincroniza .venv\Scripts\python.exe/pythonw.exe e as DLLs com o runtime
    base e valida que o interpretador do venv inicia sozinho, com prefixo
    igual ao diretorio do ambiente virtual. Retorna $true quando havia um
    redirector na entrada (ou seja, quando houve correcao nesta execucao).
    #>
    param([Parameter(Mandatory = $true)][string]$VenvDir)

    $scriptsDir = Join-Path $VenvDir 'Scripts'
    $venvPython = Join-Path $scriptsDir 'python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        throw "Interpretador do ambiente virtual nao encontrado: $venvPython"
    }

    $homeDir = Get-VenvHomeDirectory -VenvDir $VenvDir
    $wasRedirector = Test-VenvPythonRedirector -PythonExe $venvPython
    Install-VenvRuntimeFiles -SourceDir $homeDir -DestinationDir $scriptsDir

    if (Test-VenvPythonRedirector -PythonExe $venvPython) {
        throw "O interpretador de $VenvDir continua redirecionando para $homeDir."
    }

    $prefix = (& $venvPython -c "import sys; print(sys.prefix)" 2>$null |
        Select-Object -Last 1)
    if ($LASTEXITCODE -ne 0) {
        throw "O interpretador de $VenvDir nao iniciou apos a sincronizacao."
    }
    $expectedPrefix = (Resolve-Path -LiteralPath $VenvDir).Path.TrimEnd('\')
    if (("$prefix").Trim().TrimEnd('\') -ne $expectedPrefix) {
        throw "O interpretador de $VenvDir apontou para prefixo inesperado: $prefix"
    }

    return $wasRedirector
}
