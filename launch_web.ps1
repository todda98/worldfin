$root = 'C:\Users\Matteo\Documents\Unsloth Studio\Projects\Monitor-3361c38f\sandbox\worldfin'
$env:PYTHONPATH = $root
$env:WORLDFIN_LAKE = Join-Path $root 'lake'
Start-Process -FilePath (Join-Path $root '.venv\Scripts\python.exe') `
  -ArgumentList '-m','uvicorn','services.web.app:app','--host','127.0.0.1','--port','8003' `
  -WorkingDirectory $root -WindowStyle Hidden
