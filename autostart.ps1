# worldfin autostart: lancia i 3 servizi (run_local.py) detached e nascosto.
$root = 'C:\Users\Matteo\worldfin'
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
Start-Process -FilePath $py -ArgumentList 'run_local.py' -WorkingDirectory $root -WindowStyle Hidden
