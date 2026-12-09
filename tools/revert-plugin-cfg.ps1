param(
  [string]$GameBin = 'X:\Game\Chunithm\SDHD - MATE\bin',
  [string]$DataDir = 'X:\AI\DSH\chunithm tools\chunithm-streamkit\launcher\dist\data'
)
$ErrorActionPreference = 'Stop'
$src = Join-Path $GameBin 'chunithm_streamkit'
$dst = Join-Path $DataDir 'plugin-cfg'
if (Get-Process -Name 'chusanApp','amdaemon','ChunithmStreamkit*' -ErrorAction SilentlyContinue) {
  throw 'close game and launcher first'
}
$item = Get-Item -LiteralPath $src -ErrorAction SilentlyContinue
if (-not $item) { Write-Output 'src missing; nothing to revert'; exit 0 }
if (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
  Write-Output 'src is a real directory; nothing to revert'
  exit 0
}
cmd /c rmdir "$src"
New-Item -ItemType Directory -Force -Path $src | Out-Null
Get-ChildItem -LiteralPath $dst -Force | ForEach-Object {
  Move-Item -LiteralPath $_.FullName -Destination (Join-Path $src $_.Name) -Force
}
Write-Output "reverted: files moved back to $src"
