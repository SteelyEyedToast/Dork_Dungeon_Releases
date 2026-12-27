"""Rehearsal of the whole-app update against the REAL github.com (test channel of the public downloads repo), with the DUMMY game only.
  python tools/release/updater_live_rehearsal.py --work DIR --stub <dummy1.exe | dummy1-mac.zip> --expect-build N [--continue]
Starts the installed "old" dummy game with DD_UPDATE_CHANNEL=test (no test server: real HTTPS, redirects, signature), lets it
check, download, verify, test and install the new whole app, restart into it, and checks it ran and was marked good.
--continue: do not install the stub again; start the same install again (the launcher runs the app installed before, which then
updates itself again)."""
import argparse, json, os, shutil, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--work", required=True)
ap.add_argument("--stub", required=True)
ap.add_argument("--expect-build", type=int, required=True)
ap.add_argument("--continue", dest="cont", action="store_true")
ap.add_argument("--timeout", type=int, default=240)
A = ap.parse_args()
MAC = sys.platform == "darwin"
d = os.path.abspath(A.work)
fails = total = 0


def check(ok, what):
    global fails, total
    total += 1
    print(("PASS  " if ok else "FAIL  ") + what, flush=True)
    if not ok:
        fails += 1


def data_root():
    return os.path.join(d, "home", "Library", "Application Support", "DorkDungeonDummy") if MAC else os.path.join(d, "appdata", "DorkDungeonDummy")


def running():
    if MAC:
        return subprocess.run(["pgrep", "-f", d], capture_output=True).returncode == 0
    return "DorkDungeon.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq DorkDungeon.exe"], capture_output=True, text=True).stdout


inst = os.path.join(d, "install")
if not A.cont:
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "appdata"))
    os.makedirs(os.path.join(d, "home"))
    os.makedirs(inst)
    if MAC:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", A.stub, inst], check=True)
    else:
        shutil.copyfile(A.stub, os.path.join(inst, "DorkDungeon.exe"))
if MAC:
    app = [f for f in os.listdir(inst) if f.endswith(".app")][0]
    mdir = os.path.join(inst, app, "Contents", "MacOS")
    exe = os.path.join(mdir, os.listdir(mdir)[0])
else:
    exe = os.path.join(inst, "DorkDungeon.exe")
rp = os.path.join(d, "report.txt")
n0 = len(open(rp, encoding="utf8").read().splitlines()) if os.path.exists(rp) else 0
env = dict(os.environ, APPDATA=os.path.join(d, "appdata"), HOME=os.path.join(d, "home"), DD_UPDATE_REPORT=rp, DD_UPDATE_CHANNEL="test",
           DD_UPDATE_AUTOTEST="1", DD_UPDATE_QUIT_AFTER="16")
env.pop("DD_UPDATE_URL", None)
t0 = time.time()
p = subprocess.Popen([exe, "--headless"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    p.wait(timeout=A.timeout)
except subprocess.TimeoutExpired:
    p.kill()
while time.time() - t0 < A.timeout and running():
    time.sleep(1)
time.sleep(1)
lines = open(rp, encoding="utf8").read().splitlines()[n0:] if os.path.exists(rp) else []
print("\n".join(l[:200] for l in lines))


def last(key):
    for l in reversed(lines):
        if " %s=" % key in l:
            return int(l.split(" %s=" % key)[1].split(" ")[0])


check(any("is available (a full update" in l for l in lines), "the real GitHub test channel offered a full update")
check(any("status DOWNLOADING" in l for l in lines) and any("status VERIFYING" in l for l in lines) and any("status READY" in l for l in lines),
      "downloaded over HTTPS (redirects followed), signature + SHA-256 checked, tested and installed")
check(last("build") == A.expect_build and last("inner") == 1, "the game restarted into the new app (build %s, installed copy)" % last("build"))
check(any(l.startswith("good |") for l in lines), "new app marked good")
st = json.load(open(os.path.join(data_root(), "updates", "state.json")))
check(st.get("app", {}).get("build") == A.expect_build and st["app"].get("status") == "good", "state: app %d good" % A.expect_build)
print("\nDONE: %d checks, %d failed, %.0f s" % (total, fails, time.time() - t0))
sys.exit(1 if fails else 0)
