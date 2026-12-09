param(
  [string]$GameBin = 'X:\Game\Chunithm\SDHD - MATE\bin',
  [string]$DataDir = 'X:\AI\DSH\chunithm tools\chunithm-streamkit\launcher\dist\data'
)
$ErrorActionPreference = 'Stop'
$src = Join-Path $GameBin 'chunithm_streamkit'
$dst = Join-Path $DataDir 'plugin-cfg'
if (-not (Test-Path -LiteralPath $src)) { throw "not found: $src" }
if (Get-Process -Name 'chusanApp','amdaemon','ChunithmStreamkit*' -ErrorAction SilentlyContinue) {
  throw 'game or launcher is still running; close them first'
}
$item = Get-Item -LiteralPath $src
if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
  Write-Output 'already a junction; nothing to do'
  exit 0
}
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Get-ChildItem -LiteralPath $src -Force | ForEach-Object {
  Move-Item -LiteralPath $_.FullName -Destination (Join-Path $dst $_.Name) -Force
}
Remove-Item -LiteralPath $src -Force
cmd /c mklink /J "$src" "$dst" | Out-Null
if (-not (Test-Path -LiteralPath (Join-Path $src 'chunithm_streamkit.ini'))) { throw 'ini not readable after link' }
Write-Output "ok: $src -> $dst"
Write-Output 'game folder now holds only chunithm_streamkit.asi; reopen the launcher.'
