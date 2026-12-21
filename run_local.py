import os, sys, time, socket, subprocess, traceback
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT, ".env"))
LOG_DIR = os.path.join(ROOT, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "services.log")
CRASH_FILE = os.path.join(LOG_DIR, "crash.log")

SERVICES = [
    ("ingestion", "services.ingestion.app", 8001, "127.0.0.1"),
    ("analytics", "services.analytics.app", 8002, "127.0.0.1"),
    ("web", "services.web.app", 8003, os.environ.get("WORLDFIN_WEB_HOST", "127.0.0.1")),
]


def _is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    try:
        with socket.create_connection((probe_host, port), timeout=1.0):
            return True
    except Exception:
        return False


def _spawn_service(mod: str, port: int, host: str, env: dict, log_fp):
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", f"{mod}:app", "--host", host, "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=log_fp,
        stderr=log_fp,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )


def main():
    with open(CRASH_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{time.ctime()}] main() started PID {os.getpid()}\n")

    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT
    env.setdefault("WORLDFIN_LAKE", os.path.join(ROOT, "lake"))

    log_fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    procs = []
    fail_streaks = [0] * len(SERVICES)
    next_retry_at = [0.0] * len(SERVICES)

    for name, mod, port, host in SERVICES:
        if _is_port_open(port, host):
            with open(CRASH_FILE, "a", encoding="utf-8") as f:
                f.write(f"[{time.ctime()}] Service {name} port {port} already listening; skipping duplicate spawn.\n")
            procs.append((name, None))
        else:
            procs.append((name, _spawn_service(mod, port, host, env, log_fp)))

    try:
        while True:
            now = time.time()
            for i, (name, mod, port, host) in enumerate(SERVICES):
                p = procs[i][1]
                if p is None:
                    # Porta era già occupata da un altro processo: avvia solo se torna libera
                    if not _is_port_open(port, host) and now >= next_retry_at[i]:
                        procs[i] = (name, _spawn_service(mod, port, host, env, log_fp))
                    continue
                if p.poll() is not None:
                    if _is_port_open(port, host):
                        with open(CRASH_FILE, "a", encoding="utf-8") as f:
                            f.write(f"[{time.ctime()}] Service {name} exited ({p.returncode}) but port {port} is active; monitoring without respawn.\n")
                        procs[i] = (name, None)
                        fail_streaks[i] = 0
                        continue
                    fail_streaks[i] += 1
                    delay = min(30, 2 ** min(fail_streaks[i], 5))
                    if now < next_retry_at[i]:
                        continue
                    with open(CRASH_FILE, "a", encoding="utf-8") as f:
                        f.write(f"[{time.ctime()}] Service {name} died (exit {p.returncode}), restarting after {delay}s backoff...\n")
                    next_retry_at[i] = now + delay
                    procs[i] = (name, _spawn_service(mod, port, host, env, log_fp))
                else:
                    if _is_port_open(port, host):
                        fail_streaks[i] = 0
            time.sleep(2)
    except Exception as ex:
        with open(CRASH_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.ctime()}] EXCEPTION in main loop: {ex}\n{traceback.format_exc()}\n")
    finally:
        with open(CRASH_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.ctime()}] finally block executing, terminating children\n")
        for _, p in procs:
            if p is None:
                continue
            try:
                p.terminate()
            except Exception:
                pass
        try:
            log_fp.close()
        except Exception:
            pass

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        with open(CRASH_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.ctime()}] TOP-LEVEL FATAL: {e}\n{traceback.format_exc()}\n")
