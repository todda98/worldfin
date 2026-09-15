import os, sys, time, subprocess, urllib.request
ROOT = os.getcwd()
env = dict(os.environ)
env["PYTHONPATH"] = ROOT
env["WORLDFIN_LAKE"] = os.path.join(ROOT, "lake")
os.makedirs("logs", exist_ok=True)
logf = open("logs/uvi_test.log", "w", encoding="utf-8")
p = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "services.ingestion.app:app",
     "--host", "127.0.0.1", "--port", "8099"],
    cwd=ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT)
ok = False
for _ in range(20):
    time.sleep(0.5)
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=1)
        ok = (r.status == 200)
        if ok:
            break
    except Exception:
        pass
p.terminate()
logf.flush()
logf.close()
print("SERVER responder:", ok)
print("=== log uvicorn ===")
print(open("logs/uvi_test.log", encoding="utf-8", errors="replace").read()[:1500])