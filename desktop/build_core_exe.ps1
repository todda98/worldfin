$ErrorActionPreference = "Stop"
$csc = Get-ChildItem "C:\Windows\Microsoft.NET\Framework64" -Filter "csc.exe" -Recurse | Select-Object -First 1 -ExpandProperty FullName
if (-not $csc) { throw "csc.exe not found" }

$src = Join-Path $PSScriptRoot "WorldFinCoreLauncher.cs"
$distDir = Join-Path $PSScriptRoot "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$out = Join-Path $distDir "WorldFin-Core.exe"

& $csc /nologo /target:exe /optimize+ /out:$out $src
if ($LASTEXITCODE -ne 0) { throw "Compilation failed" }

Write-Host "Built (gitignored): $out"
Write-Host "Size : $((Get-Item $out).Length) bytes"
