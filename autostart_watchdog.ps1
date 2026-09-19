# worldfin watchdog: se le porte dei servizi sono down, rilancia via restart.sh (idempotente).
$root = 'C:/Users/Matteo/worldfin'
function Test-WfPort($p) {
  try {
    $c = New-Object Net.Sockets.TcpClient
    $ar = $c.BeginConnect('127.0.0.1', $p)
    if (-not $ar.AsyncWaitHandle.WaitOne(800)) { return $false }
    if ($c.Connected) { $c.Close(); return $true }
  } catch {}
  return $false
}
if ((Test-WfPort 8001) -and (Test-WfPort 8002) -and (Test-WfPort 8003)) { exit 0 }
$bash = 'C:/Program Files/Git/bin/bash.exe'
Start-Process -FilePath $bash -ArgumentList @('-l','/c/Users/Matteo/worldfin/restart.sh') -WorkingDirectory $root -WindowStyle Hidden
