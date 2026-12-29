"""Shared test helpers. Every test gets its own VM and a throw-away disk; tests run in parallel."""
import concurrent.futures as cf, contextlib, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from agent import Agent; from vm import VM
IMG = Path(os.environ.get("ANACHRON_IMG", ROOT / "build/anachron.img"))
READY = "ANACHRON M1 READY"
TESTS = []

def test(f): TESTS.append(f); return f
def has(text, *want):
    for w in want: assert w in text, f"{w!r} not in:\n{text}"
def eq(got, want): assert got == want, f"got {got!r}\nwanted {want!r}"

def booted(**kw):
    v = VM(kw.pop("image", IMG), **kw)
    try: v.wait(READY, 25); v.wait(lambda s: s.endswith("C:\\>"), 8); return v
    except BaseException: v.close(); raise

@contextlib.contextmanager
def agent_vm(**kw):
    with VM(kw.pop("image", IMG), agent=True, **kw) as v:
        try: yield Agent(v)
        finally:        # instructions the kernel did not know, from all tests together
            odd = [l for l in v.debug().splitlines() if "guest fault" in l]
            if odd:
                with open(ROOT / "build/heart/odd.log", "a") as f: f.write("\n".join(odd) + "\n")

def main():
    want = sys.argv[1:]; todo = [t for t in TESTS if not want or t.__name__ in want]; t0 = time.time(); bad = 0
    def go(t):
        s = time.time()
        try: t(); return t, None, time.time() - s
        except Exception as e: return t, f"{type(e).__name__}: {e}", time.time() - s
    with cf.ThreadPoolExecutor(6) as ex:
        for t, e, d in ex.map(go, todo): bad += bool(e); print(f"{'FAIL' if e else 'pass'}  {t.__name__:40} {d:5.1f}s" + (f"\n{e}" if e else ""), flush=True)
    print(f"{len(todo)-bad}/{len(todo)} passed in {time.time()-t0:.1f}s"); return bool(bad)
