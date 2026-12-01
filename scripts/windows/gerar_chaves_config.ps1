param(
    [string]$BaseDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
)

$ErrorActionPreference = "Stop"

function New-FolhaPontoKey {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param()

    if ($PSCmdlet.ShouldProcess('Gerar chave dedicada de 32 bytes para o config.ini') -eq $false) {
        return $null
    }

    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    }
    finally {
        $rng.Dispose()
    }
    [Convert]::ToBase64String($bytes)
}

$configExample = Join-Path $BaseDir "config.ini.example"
$configPath = Join-Path $BaseDir "config.ini"

if (-not (Test-Path -LiteralPath $configExample)) {
    throw "Arquivo config.ini.example nao encontrado em $BaseDir"
}

if (Test-Path -LiteralPath $configPath) {
    throw "config.ini ja existe. Remova ou renomeie o arquivo antes de gerar novas chaves."
}

$secretKey = New-FolhaPontoKey
$backupKey = New-FolhaPontoKey
$fieldKey = New-FolhaPontoKey

$content = Get-Content -LiteralPath $configExample -Raw
$content = $content -replace "(?m)^secret_key\s*=.*$", "secret_key = $secretKey"
$content = $content -replace "(?m)^backup_key\s*=.*$", "backup_key = $backupKey"
$content = $content -replace "(?m)^field_key\s*=.*$", "field_key = $fieldKey"

$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText($configPath, $content, $utf8NoBom)

Write-Host "config.ini criado com chaves novas."
Write-Host "Guarde uma copia segura dessas chaves fora do GitHub."
