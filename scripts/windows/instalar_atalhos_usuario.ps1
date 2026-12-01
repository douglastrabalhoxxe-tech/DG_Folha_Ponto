param(
    [string]$BaseDir = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($BaseDir)) {
    $BaseDir = Resolve-Path (Join-Path $PSScriptRoot "..\..")
} else {
    $BaseDir = Resolve-Path $BaseDir
}

$target = Join-Path $BaseDir "dist\FolhaPontoTray.exe"
$icon = $target

if (-not (Test-Path -LiteralPath $target)) {
    throw "Inicializador nao encontrado: $target"
}

function New-FolhaShortcut {
    [CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
    param(
        [Parameter(Mandatory = $true)][string]$ShortcutPath
    )

    if ($PSCmdlet.ShouldProcess($ShortcutPath, 'Criar atalho do painel administrativo') -eq $false) {
        return
    }

    $parent = Split-Path -Parent $ShortcutPath
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }

    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($ShortcutPath)
    $shortcut.TargetPath = $target
    $shortcut.WorkingDirectory = $BaseDir
    $shortcut.Description = "Painel administrativo dos servidores Folha Ponto e Fluxo de Caixa"
    if (Test-Path -LiteralPath $icon) {
        $shortcut.IconLocation = $icon
    }
    $shortcut.Save()
}

$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Folha_Ponto"
$taskbar = Join-Path $env:APPDATA "Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"

$shortcutName = "Folha Ponto - Painel dos Servidores.lnk"
New-FolhaShortcut -ShortcutPath (Join-Path $desktop $shortcutName)
New-FolhaShortcut -ShortcutPath (Join-Path $startMenu $shortcutName)
New-FolhaShortcut -ShortcutPath (Join-Path $taskbar $shortcutName)

Write-Host "Atalhos criados:"
Write-Host "- Desktop: $(Join-Path $desktop $shortcutName)"
Write-Host "- Menu Iniciar: $(Join-Path $startMenu $shortcutName)"
Write-Host "- Taskbar pinned folder: $(Join-Path $taskbar $shortcutName)"
Write-Host "Observacao: algumas versoes do Windows exigem fixar manualmente depois que o atalho aparece."
