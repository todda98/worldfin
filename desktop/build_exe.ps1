$ErrorActionPreference = "Stop"
$csc = Get-ChildItem "C:\Windows\Microsoft.NET\Framework64" -Filter "csc.exe" -Recurse | Select-Object -First 1 -ExpandProperty FullName
if (-not $csc) { throw "csc.exe not found" }

$src = Join-Path $PSScriptRoot "WorldFinLauncher.cs"
$distDir = Join-Path $PSScriptRoot "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$out = Join-Path $distDir "WorldFin.exe"

& $csc /nologo /target:winexe /optimize+ `
  /reference:System.Windows.Forms.dll `
  /reference:System.Drawing.dll `
  /reference:System.IO.Compression.FileSystem.dll `
  /out:$out $src
if ($LASTEXITCODE -ne 0) { throw "Compilation failed" }

$hash = (Get-FileHash -Path $out -Algorithm SHA256).Hash.ToLower()
"$hash  WorldFin.exe" | Set-Content -Path (Join-Path $distDir "SHA256SUMS.txt") -Encoding ascii

Write-Host "Built: $out"
Write-Host "Size : $((Get-Item $out).Length) bytes"
Write-Host "SHA256: $hash"
