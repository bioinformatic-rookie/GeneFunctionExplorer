# 在桌面创建 GeneFunctionExplorer 快捷方式（含自定义图标）
# 用法：右键 → 使用 PowerShell 运行；或在 PowerShell 中执行：
#   powershell -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1

param([string]$Name = "GeneFunctionExplorer")

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$start = Join-Path $root "start.bat"
$icon = Join-Path $root "static\icon.ico"
$desktop = [Environment]::GetFolderPath("Desktop")
if (-not $desktop) { $desktop = Join-Path $env:USERPROFILE "Desktop" }

if (-not (Test-Path $start)) {
  Write-Output "ERROR: start.bat not found at $start"
  exit 1
}

$lnk = Join-Path $desktop "$Name.lnk"
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath = "cmd.exe"
$sc.Arguments = '/c ""' + $start + '""'
$sc.WorkingDirectory = $root
$sc.IconLocation = $icon + ",0"
$sc.Description = "GeneFunctionExplorer - Gene annotation & domain validation"
$sc.Save()

Write-Output "Desktop shortcut created: $lnk"
