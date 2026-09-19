#!/usr/bin/env bash
# Cold restart dei servizi worldfin: uccide chi tiene le porte, rilancia detached.
set -u
cd "$(dirname "$0")"
mkdir -p logs
PORTS="8001 8002 8003"

kill_ports() {
  for p in $PORTS; do
    pid=$(netstat -ano | awk -v p=$p '$4=="LISTENING" && $2 ~ (":"p"$"){print $5}' | head -1)
    if [ -n "$pid" ]; then
      taskkill //PID "$pid" //F >/dev/null 2>&1 && echo "[stop] porta $p -> PID $pid chiuso"
    fi
  done
}

wait_free() {
  for i in $(seq 1 30); do
    busy=0
    for p in $PORTS; do
      pid=$(netstat -ano | awk -v p=$p '$4=="LISTENING" && $2 ~ (":"p"$"){print $5}' | head -1)
      [ -n "$pid" ] && busy=1
    done
    [ "$busy" = 0 ] && break
    sleep 1
  done
}

echo "[restart] stop..."
kill_ports
wait_free

PY="$PWD/.venv/Scripts/python.exe"
[ -x "$PY" ] || PY=python3
[ -x "$PY" ] || PY=python
echo "[restart] start (detached) -> logs/services.log"
nohup "$PY" run_local.py >>logs/services.log 2>&1 &
disown

# verifica
ok=0
for i in $(seq 1 30); do
  up=0
  for p in $PORTS; do
    code=$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:$p/ 2>/dev/null)
    case "$code" in ""|000) ;; *) up=$((up+1));; esac
  done
  if [ "$up" = 3 ]; then ok=1; break; fi
  sleep 1
done
if [ "$ok" = 1 ]; then echo "[restart] OK: i 3 servizi rispondono (200)."; else echo "[restart] ATTENZIONE: non tutti i servizi hanno risposto entro il timeout. Controlla logs/services.log."; fi
