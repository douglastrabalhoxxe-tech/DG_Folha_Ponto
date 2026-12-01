[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BaseDir,
    [switch]$Completo
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Write-Step {
    param([Parameter(Mandatory = $true)][string]$Message)
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Assert-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Execute instalar.bat com a opcao Executar como administrador."
    }
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter()][string[]]$Arguments = @(),
        [Parameter(Mandatory = $true)][string]$Description
    )

    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Description falhou (codigo $LASTEXITCODE)."
    }
}

function Get-PythonVersion {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter()][string[]]$PrefixArguments = @()
    )

    try {
        $raw = (& $FilePath @PrefixArguments -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')" 2>$null | Select-Object -Last 1).Trim()
        if ($LASTEXITCODE -eq 0 -and $raw -match '^\d+\.\d+\.\d+$') {
            return [version]$raw
        }
    } catch {
    }
    return $null
}

function Get-BasePython {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    $portablePython = Join-Path $ProjectRoot "tools\python\python.exe"
    $portableVersion = if (Test-Path -LiteralPath $portablePython -PathType Leaf) {
        Get-PythonVersion -FilePath $portablePython
    }
    if ($portableVersion -and $portableVersion -ge [version]"3.12") {
        return [pscustomobject]@{
            FilePath = $portablePython
            PrefixArguments = @()
            Version = $portableVersion
            Source = "runtime portatil da pasta tools\\python"
        }
    }

    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($requestedVersion in @("3.14", "3.13", "3.12")) {
            $prefix = @("-$requestedVersion")
            $version = Get-PythonVersion -FilePath $py.Source -PrefixArguments $prefix
            if ($version -and $version -ge [version]"3.12") {
                return [pscustomobject]@{
                    FilePath = $py.Source
                    PrefixArguments = $prefix
                    Version = $version
                    Source = "Python $version registrado no Windows"
                }
            }
        }
    }

    foreach ($candidate in (Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        if (-not $candidate.Source -or $candidate.Source -like "*\Microsoft\WindowsApps\python.exe") {
            continue
        }
        $version = Get-PythonVersion -FilePath $candidate.Source
        if ($version -and $version -ge [version]"3.12") {
            return [pscustomobject]@{
                FilePath = $candidate.Source
                PrefixArguments = @()
                Version = $version
                Source = "Python disponivel no PATH"
            }
        }
    }

    return $null
}

function Install-PythonWithWinget {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "Python 3.12+ nao foi encontrado e o winget nao esta disponivel. Copie tools\\python da maquina anterior ou instale Python 3.14 (64 bits) e execute instalar.bat novamente."
    }

    Write-Step "Instalando Python 3.14 pelo Windows Package Manager"
    Invoke-Checked -FilePath $winget.Source -Arguments @(
        "install", "--id", "Python.Python.3.14", "--exact", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
        "--disable-interactivity"
    ) -Description "A instalacao do Python"
}

function Install-CloudflaredWithWinget {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "cloudflared nao foi encontrado e o winget nao esta disponivel. Copie tools\\cloudflared da maquina anterior ou instale Cloudflare.cloudflared e execute instalar.bat novamente."
    }

    Write-Step "Instalando cloudflared pelo Windows Package Manager"
    Invoke-Checked -FilePath $winget.Source -Arguments @(
        "install", "--id", "Cloudflare.cloudflared", "--exact", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
        "--disable-interactivity"
    ) -Description "A instalacao do cloudflared"
}

function Install-GitWithWinget {
    if (Get-Command git.exe -ErrorAction SilentlyContinue) {
        return
    }

    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "Git nao foi encontrado e o winget nao esta disponivel. Instale Git for Windows e execute instalar.bat novamente."
    }

    Write-Step "Instalando Git for Windows"
    Invoke-Checked -FilePath $winget.Source -Arguments @(
        "install", "--id", "Git.Git", "--exact", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
        "--disable-interactivity"
    ) -Description "A instalacao do Git"
}

function Get-VsWhere {
    foreach ($candidate in @(
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe",
        "$env:ProgramFiles\Microsoft Visual Studio\Installer\vswhere.exe"
    )) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    return $null
}

function Test-VisualStudioBuildTools {
    $vswhere = Get-VsWhere
    if (-not $vswhere) {
        return $false
    }
    $instances = & $vswhere "-products" "Microsoft.VisualStudio.Product.BuildTools" "-requires" "Microsoft.VisualStudio.Workload.MSBuildTools" "-format" "json"
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($instances -join ""))) {
        return $false
    }
    try {
        return @($instances -join "`n" | ConvertFrom-Json).Count -gt 0
    } catch {
        return $false
    }
}

function Install-VisualStudioBuildToolsWithWinget {
    if (Test-VisualStudioBuildTools) {
        return
    }

    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "As Ferramentas de Build do Visual Studio 2022 nao foram encontradas e o winget nao esta disponivel. Instale Microsoft.VisualStudio.2022.BuildTools com a carga MSBuild e execute instalar.bat novamente."
    }

    Write-Step "Instalando Ferramentas de Build do Visual Studio 2022"
    Invoke-Checked -FilePath $winget.Source -Arguments @(
        "install", "--id", "Microsoft.VisualStudio.2022.BuildTools", "--exact", "--version", "17.14.31", "--silent",
        "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity",
        "--override", "--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.MSBuildTools --includeRecommended"
    ) -Description "A instalacao das Ferramentas de Build do Visual Studio"

    if (-not (Test-VisualStudioBuildTools)) {
        throw "As Ferramentas de Build do Visual Studio foram instaladas, mas a carga MSBuild nao foi localizada. Execute instalar.bat novamente apos concluir a instalacao."
    }
}

function Get-JavaHome {
    $configuredJavaHome = [Environment]::GetEnvironmentVariable("JAVA_HOME", "Machine")
    if (-not $configuredJavaHome) {
        $configuredJavaHome = $env:JAVA_HOME
    }
    if ($configuredJavaHome -and (Test-Path -LiteralPath (Join-Path $configuredJavaHome "bin\javac.exe") -PathType Leaf)) {
        return $configuredJavaHome
    }

    $javac = Get-Command javac.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($javac -and $javac.Source) {
        return (Split-Path -Parent (Split-Path -Parent $javac.Source))
    }

    $adoptiumRoot = "C:\Program Files\Eclipse Adoptium"
    if (Test-Path -LiteralPath $adoptiumRoot -PathType Container) {
        $candidate = Get-ChildItem -LiteralPath $adoptiumRoot -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "bin\javac.exe") -PathType Leaf } |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1
        if ($candidate) {
            return $candidate.FullName
        }
    }

    return $null
}

function Install-JdkWithWinget {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "JDK 17 nao foi encontrado e o winget nao esta disponivel. Instale Eclipse Adoptium Temurin 17 JDK e execute instalar.bat novamente."
    }

    Write-Step "Instalando JDK 17 para os APKs Android"
    Invoke-Checked -FilePath $winget.Source -Arguments @(
        "install", "--id", "EclipseAdoptium.Temurin.17.JDK", "--exact", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
        "--disable-interactivity"
    ) -Description "A instalacao do JDK 17"
}

function Install-AndroidCommandLineTools {
    param([Parameter(Mandatory = $true)][string]$SdkRoot)

    $sdkManager = Join-Path $SdkRoot "cmdline-tools\latest\bin\sdkmanager.bat"
    if (Test-Path -LiteralPath $sdkManager -PathType Leaf) {
        return $sdkManager
    }

    $archiveUrl = "https://dl.google.com/android/repository/commandlinetools-win-15859902_latest.zip"
    $expectedHash = "90ae805d20434428bffcb699c290860f19bb5f66a67e6b330067e3de801fb04a"
    $temporaryRoot = Join-Path $env:TEMP ("folha-ponto-android-tools-" + [guid]::NewGuid().ToString("N"))
    $archive = Join-Path $temporaryRoot "commandlinetools-win.zip"
    $extracted = Join-Path $temporaryRoot "extraido"
    $target = Join-Path $SdkRoot "cmdline-tools\latest"

    try {
        New-Item -ItemType Directory -Path $temporaryRoot -Force | Out-Null
        Write-Step "Baixando Android SDK Command-line Tools oficial"
        . "$PSScriptRoot\lib\Invoke-VerifiedDownload.ps1"
        Invoke-VerifiedDownload -Uri $archiveUrl -OutFile $archive -ExpectedSha256 $expectedHash

        Expand-Archive -LiteralPath $archive -DestinationPath $extracted -Force
        $source = Join-Path $extracted "cmdline-tools"
        if (-not (Test-Path -LiteralPath (Join-Path $source "bin\sdkmanager.bat") -PathType Leaf)) {
            throw "O pacote oficial do Android SDK nao contem sdkmanager.bat na estrutura esperada."
        }

        if (Test-Path -LiteralPath $target) {
            $previous = "$target.anterior-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
            Move-Item -LiteralPath $target -Destination $previous
            Write-Host "Ferramentas Android incompletas anteriores preservadas em: $previous" -ForegroundColor Yellow
        }
        New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
        Move-Item -LiteralPath $source -Destination $target
    } finally {
        if (Test-Path -LiteralPath $temporaryRoot) {
            Remove-Item -LiteralPath $temporaryRoot -Recurse -Force
        }
    }

    if (-not (Test-Path -LiteralPath $sdkManager -PathType Leaf)) {
        throw "sdkmanager.bat nao ficou disponivel apos a instalacao."
    }
    return $sdkManager
}

function Set-AndroidSdkLocalProperties {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectDir,
        [Parameter(Mandatory = $true)][string]$SdkRoot
    )

    if ($PSCmdlet.ShouldProcess($ProjectDir, 'Gravar local.properties com o caminho do Android SDK') -eq $false) {
        return
    }

    $propertiesPath = Join-Path $ProjectDir "local.properties"
    $sdkLine = "sdk.dir=" + $SdkRoot.Replace("\", "/")
    $lines = if (Test-Path -LiteralPath $propertiesPath -PathType Leaf) {
        @(Get-Content -LiteralPath $propertiesPath)
    } else {
        @()
    }
    $updated = $false
    $newLines = [System.Collections.Generic.List[string]]::new()
    foreach ($line in $lines) {
        if ($line -match '^\s*sdk\.dir\s*=') {
            $updated = $true
            [void]$newLines.Add($sdkLine)
        } else {
            [void]$newLines.Add($line)
        }
    }
    if (-not $updated) {
        [void]$newLines.Add($sdkLine)
    }
    Set-Content -LiteralPath $propertiesPath -Value $newLines -Encoding UTF8
}

function Install-AndroidBuildChain {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    $javaHome = Get-JavaHome
    if (-not $javaHome) {
        Install-JdkWithWinget
        $javaHome = Get-JavaHome
    }
    if (-not $javaHome) {
        throw "O JDK 17 nao ficou disponivel apos a instalacao. Feche este terminal, abra instalar.bat novamente como administrador e tente de novo."
    }

    $env:JAVA_HOME = $javaHome
    [Environment]::SetEnvironmentVariable("JAVA_HOME", $javaHome, "Machine")
    Write-Host "JDK para Android: $javaHome"

    $sdkRoot = Join-Path $ProjectRoot "tools\android-sdk"
    New-Item -ItemType Directory -Path $sdkRoot -Force | Out-Null
    $env:ANDROID_SDK_ROOT = $sdkRoot
    $env:ANDROID_HOME = $sdkRoot
    [Environment]::SetEnvironmentVariable("ANDROID_SDK_ROOT", $sdkRoot, "Machine")
    [Environment]::SetEnvironmentVariable("ANDROID_HOME", $sdkRoot, "Machine")

    $sdkManager = Install-AndroidCommandLineTools -SdkRoot $sdkRoot
    Write-Step "Aceitando licencas e instalando Android SDK API 36"
    1..80 | ForEach-Object { "y" } | & $sdkManager "--sdk_root=$sdkRoot" "--licenses"
    if ($LASTEXITCODE -ne 0) {
        throw "A aceitacao das licencas do Android SDK falhou (codigo $LASTEXITCODE)."
    }
    Invoke-Checked -FilePath $sdkManager -Arguments @(
        "--sdk_root=$sdkRoot", "platform-tools", "platforms;android-36", "build-tools;36.0.0"
    ) -Description "A instalacao das plataformas Android"

    foreach ($androidProject in @("android\folha-ponto-apk", "android\folha-ponto-terminal-apk")) {
        $projectPath = Join-Path $ProjectRoot $androidProject
        $gradleWrapper = Join-Path $projectPath "gradlew.bat"
        if (-not (Test-Path -LiteralPath $gradleWrapper -PathType Leaf)) {
            throw "Gradle Wrapper ausente: $androidProject\\gradlew.bat"
        }
        Set-AndroidSdkLocalProperties -ProjectDir $projectPath -SdkRoot $sdkRoot
        Write-Step "Baixando dependencias e gerando APK debug: $androidProject"
        Push-Location -LiteralPath $projectPath
        try {
            Invoke-Checked -FilePath $gradleWrapper -Arguments @("--no-daemon", "--console=plain", ":app:assembleDebug") -Description "A compilacao debug de $androidProject"
        } finally {
            Pop-Location
        }
    }
}

function Get-VenvVersion {
    param([Parameter(Mandatory = $true)][string]$VenvPython)
    return Get-PythonVersion -FilePath $VenvPython
}

if ($Completo) {
    Assert-Administrator
}
$BaseDir = (Resolve-Path -LiteralPath $BaseDir).Path.TrimEnd('\\')
Set-Location -LiteralPath $BaseDir

Write-Host "===============================================" -ForegroundColor DarkCyan
Write-Host " INSTALADOR COMPLETO - FOLHA PONTO" -ForegroundColor Green
Write-Host " Pasta: $BaseDir"
Write-Host "===============================================" -ForegroundColor DarkCyan

foreach ($required in @("app.py", "requirements.txt", "config.ini")) {
    $requiredPath = Join-Path $BaseDir $required
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Arquivo obrigatorio ausente: $required. Para preservar os dados e chaves, copie a pasta completa (incluindo config.ini) antes de instalar."
    }
}
if ($Completo -and -not (Test-Path -LiteralPath (Join-Path $BaseDir "requirements-dev.txt") -PathType Leaf)) {
    throw "Arquivo obrigatorio ausente para o modo completo: requirements-dev.txt"
}

if (-not (Test-Path -LiteralPath (Join-Path $BaseDir "dados") -PathType Container)) {
    throw "A pasta dados esta ausente. Interrompido para evitar criar uma instalacao vazia sobre a transferencia."
}

Write-Step "Preservando configuracao e preparando diretorios locais"
foreach ($directory in @("dados\backup", "runtime", "documentação")) {
    New-Item -ItemType Directory -Path (Join-Path $BaseDir $directory) -Force | Out-Null
}
if (-not (Test-Path -LiteralPath (Join-Path $BaseDir ".env"))) {
    Copy-Item -LiteralPath (Join-Path $BaseDir ".env.example") -Destination (Join-Path $BaseDir ".env")
    Write-Host "Arquivo .env criado a partir do modelo local." -ForegroundColor Yellow
}

$python = Get-BasePython -ProjectRoot $BaseDir
if (-not $python) {
    Install-PythonWithWinget
    $python = Get-BasePython -ProjectRoot $BaseDir
}
if (-not $python) {
    throw "Nao foi possivel localizar o Python logo apos a instalacao. Feche este terminal, abra instalar.bat novamente como administrador e tente de novo."
}
Write-Host "Python selecionado: $($python.Version) ($($python.Source))"

$venvDir = Join-Path $BaseDir ".venv"
$venvPython = Join-Path $venvDir "Scripts\python.exe"
$venvVersion = if (Test-Path -LiteralPath $venvPython -PathType Leaf) { Get-VenvVersion -VenvPython $venvPython }
$needVenv = -not $venvVersion -or $venvVersion.Major -ne $python.Version.Major -or $venvVersion.Minor -ne $python.Version.Minor

if ($needVenv) {
    if (Test-Path -LiteralPath $venvDir) {
        $backupVenv = "$venvDir.anterior-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
        Write-Host "Ambiente virtual antigo/incompativel preservado em: $backupVenv" -ForegroundColor Yellow
        Move-Item -LiteralPath $venvDir -Destination $backupVenv
    }
    Write-Step "Criando ambiente virtual local"
    Invoke-Checked -FilePath $python.FilePath -Arguments @($python.PrefixArguments + @("-m", "venv", $venvDir)) -Description "A criacao do ambiente virtual"
}

if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    throw "O ambiente virtual nao foi criado corretamente: $venvPython"
}

Write-Step "Instalando dependencias Python de execucao"
Invoke-Checked -FilePath $venvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip") -Description "A atualizacao do pip"
Invoke-Checked -FilePath $venvPython -Arguments @("-m", "pip", "install", "--require-virtualenv", "-r", (Join-Path $BaseDir "requirements.txt")) -Description "A instalacao das dependencias Python"
Invoke-Checked -FilePath $venvPython -Arguments @("-m", "pip", "check") -Description "A verificacao das dependencias Python"

Write-Step "Preparando modelos de reconhecimento facial e runtime offline"
Invoke-Checked -FilePath $venvPython -Arguments @((Join-Path $BaseDir "scripts\dev\instalar_modelos_reconhecimento_facial.py")) -Description "A preparacao dos modelos faciais"

if ($Completo) {
    Write-Step "Instalando dependencias de desenvolvimento e navegador Chromium"
    Invoke-Checked -FilePath $venvPython -Arguments @("-m", "pip", "install", "--require-virtualenv", "-r", (Join-Path $BaseDir "requirements-dev.txt")) -Description "A instalacao das dependencias de desenvolvimento"
    Invoke-Checked -FilePath $venvPython -Arguments @("-m", "playwright", "install", "chromium") -Description "A instalacao do Chromium do Playwright"
}

Write-Step "Validando os modulos instalados (sem iniciar o servidor)"
if ($Completo) {
    $validationCommand = "import flask, flask_wtf, waitress, cryptography, cv2, numpy, reportlab, flasgger, redis, playwright; print('Modulos Python obrigatorios: OK')"
} else {
    $validationCommand = "import flask, flask_wtf, waitress, cryptography, cv2, numpy, reportlab, flasgger, redis; print('Modulos Python obrigatorios: OK')"
}
Invoke-Checked -FilePath $venvPython -Arguments @("-c", $validationCommand) -Description "A validacao dos modulos Python"

if ($Completo) {
    Install-GitWithWinget
    Install-VisualStudioBuildToolsWithWinget
    Install-AndroidBuildChain -ProjectRoot $BaseDir

    $cloudflared = Join-Path $BaseDir "tools\cloudflared\cloudflared.exe"
    if (-not (Test-Path -LiteralPath $cloudflared -PathType Leaf) -and -not (Get-Command cloudflared.exe -ErrorAction SilentlyContinue)) {
        Install-CloudflaredWithWinget
    }
} else {
    Write-Host "Modo padrao: Git, Cloudflare Tunnel, ferramentas de desenvolvimento e APKs Android nao foram instalados." -ForegroundColor DarkYellow
    Write-Host "Para prepara-los, execute como administrador: instalar.bat completo" -ForegroundColor DarkYellow
}
if (-not (Test-Path -LiteralPath (Join-Path $BaseDir "tools\redis\redis-server.exe") -PathType Leaf)) {
    Write-Host "AVISO: Redis portatil nao foi encontrado. O servidor inicia com fallback seguro em memoria." -ForegroundColor Yellow
}

Write-Host "`nDependencias instaladas e verificadas com sucesso." -ForegroundColor Green
Write-Host "Nenhum servidor, servico Windows ou tunel foi iniciado/alterado por este instalador." -ForegroundColor Yellow
if ($Completo) {
    Write-Host "Os dois APKs debug foram gerados para confirmar a cadeia Android. Chaves de assinatura existentes nunca foram alteradas."
}
Write-Host "Quando desejar gerenciar os sistemas: dist\FolhaPontoTray.exe"
