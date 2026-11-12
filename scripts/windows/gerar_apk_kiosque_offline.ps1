[CmdletBinding()]
param(
    [switch]$DebugBuild
)

$ErrorActionPreference = "Stop"
$BaseDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$AndroidDir = Join-Path $BaseDir "android\folha-ponto-terminal-apk"
$PythonExe = Join-Path $BaseDir ".venv\Scripts\python.exe"
$Generator = Join-Path $BaseDir "scripts\android\gerar_kiosque_offline_assets.py"
$env:GRADLE_USER_HOME = Join-Path $BaseDir "runtime\gradle-cache"
$PortableJavaHome = Join-Path $BaseDir "runtime\jdk-17-temurin"
$PortableAndroidSdk = Join-Path $BaseDir "runtime\android-sdk"

if (-not $env:JAVA_HOME -and (Test-Path -LiteralPath (Join-Path $PortableJavaHome "bin\java.exe"))) {
    $env:JAVA_HOME = $PortableJavaHome
}
if (-not $env:ANDROID_HOME -and (Test-Path -LiteralPath (Join-Path $PortableAndroidSdk "platforms"))) {
    $env:ANDROID_HOME = $PortableAndroidSdk
}
if (-not $env:ANDROID_SDK_ROOT -and $env:ANDROID_HOME) {
    $env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
}

if (-not (Test-Path -LiteralPath $PythonExe)) {
    throw "Python do ambiente virtual nao encontrado em $PythonExe"
}

& $PythonExe $Generator
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao gerar os ativos autonomos do quiosque."
}

$task = if ($DebugBuild) { "assembleDebug" } else { "assembleRelease" }
Push-Location $AndroidDir
try {
    & .\gradlew.bat --no-daemon clean $task
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao compilar o APK do quiosque."
    }
}
finally {
    Pop-Location
}

$variant = if ($DebugBuild) { "debug" } else { "release" }
$apk = Get-ChildItem -LiteralPath (Join-Path $AndroidDir "app\build\outputs\apk\$variant") -Filter "*.apk" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1
if (-not $apk) {
    throw "APK compilado nao encontrado."
}

$destinationDir = Join-Path $BaseDir "runtime\apk"
New-Item -ItemType Directory -Path $destinationDir -Force | Out-Null
$destination = Join-Path $destinationDir $apk.Name
Copy-Item -LiteralPath $apk.FullName -Destination $destination -Force
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $destination).Hash.ToLowerInvariant()
Set-Content -LiteralPath "$destination.sha256" -Value "$hash  $($apk.Name)" -Encoding ascii

Write-Host "APK: $destination"
Write-Host "SHA256: $hash"
