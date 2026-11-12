param(
    [Parameter(Mandatory = $true)]
    [string]$Root,
    [string]$ServiceAccount = "FolhaPontoSvc"
)

$ErrorActionPreference = "Stop"

$resolved = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path
$item = Get-Item -LiteralPath $resolved -Force
if (-not $item.PSIsContainer) {
    throw "A raiz precisa ser um diretório existente."
}

$rootName = $item.FullName.TrimEnd('\')
$driveRoot = [IO.Path]::GetPathRoot($item.FullName).TrimEnd('\')
if ($rootName -eq $driveRoot -or $rootName -match '^[A-Za-z]:$') {
    throw "Raiz ampla rejeitada; informe um diretório de dados/runtime específico."
}

Write-Host "[DRY-RUN] Nenhuma ACL será alterada."
Write-Host "Raiz: $rootName"
Write-Host "Conta planejada: $ServiceAccount"
Write-Host "ACL atual:"
& icacls.exe $rootName
if ($LASTEXITCODE -ne 0) {
    throw "Não foi possível ler a ACL atual."
}

$acl = Get-Acl -LiteralPath $rootName
$broadWrite = $acl.Access | Where-Object {
    $_.AccessControlType -eq "Allow" -and
    $_.FileSystemRights.ToString() -match "Write|Modify|FullControl" -and
    $_.IdentityReference.Value -match "Everyone|Users|Authenticated Users"
}
if ($broadWrite) {
    Write-Host "[ALERTA] Existem concessões amplas de escrita; revisão manual necessária."
} else {
    Write-Host "[OK] Nenhuma concessão ampla de escrita detectada."
}
Write-Host "Planejado: serviço escreve somente em runtime/dados; programa/config/chaves permanecem somente leitura."
