import os, sys, time, subprocess
from dotenv import load_dotenv
ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT, ".env"))
SERVICES = [("ingestion", "services.ingestion.app", 8001),
            ("analytics", "services.analytics.app", 8002),
            ("web", "services.web.app", 8003)]
def main():
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT
    env.setdefault("WORLDFIN_LAKE", os.path.join(ROOT, "lake"))
    procs = []
    for name, mod, port in SERVICES:
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", f"{mod}:app",
                              "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env)
        procs.append((name, p))
        print(f"[run] {name} -> 127.0.0.1:{port}")
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for _, p in procs: p.terminate()
if __name__ == "__main__": main()
