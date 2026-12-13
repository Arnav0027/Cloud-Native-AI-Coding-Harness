"""Load test. Usage: python loadtest.py <repo_path> 5 10 20 50"""
import json, re, statistics, sys, threading, time, urllib.request

API = "http://localhost:8000"

def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def mem_available_gb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable"):
            return int(line.split()[1]) / 1024 / 1024

def one_batch(repo, n):
    mem_start = mem_available_gb()
    mem_min = mem_start
    t0 = time.time()
    ids = []
    def start():
        ids.append(call("POST", "/runs", {"repo": repo, "task": "load test: fix the bug in calc.py"})["id"])
    threads = [threading.Thread(target=start) for _ in range(n)]
    for t in threads: t.start()
    for t in threads: t.join()
    peak = 0
    runs = []
    while time.time() - t0 < 900:
        runs = [call("GET", f"/runs/{i}") for i in ids]
        running = sum(r["status"] == "running" for r in runs)
        peak = max(peak, running)
        mem_min = min(mem_min, mem_available_gb())
        if all(r["status"] in ("done", "failed") for r in runs):
            break
        time.sleep(1)
    wall = time.time() - t0
    done = [r for r in runs if r["status"] == "done"]
    failed = [r for r in runs if r["status"] == "failed"]
    totals = [r["events"][-1]["ts"] - r["created"] for r in done if r["events"]]
    readies = []
    for r in done:
        for e in r["events"]:
            m = re.search(r"ready in ([\d.]+)s", e["data"].get("message", ""))
            if m: readies.append(float(m.group(1)))
    errors = {e["data"].get("message", "")[:120] for r in failed for e in r["events"] if e["kind"] == "error"}
    print(f"\n=== {n} runs at once ===")
    print(f"finished: {len(done)} done, {len(failed)} failed, wall time {wall:.1f}s")
    print(f"peak running at once: {peak}")
    if totals:
        print(f"time per run: median {statistics.median(totals):.1f}s, max {max(totals):.1f}s")
    if readies:
        print(f"sandbox ready time: median {statistics.median(readies):.2f}s, max {max(readies):.2f}s")
    print(f"memory available: {mem_start:.1f} GB at start, lowest {mem_min:.1f} GB")
    for e in list(errors)[:3]:
        print("  error:", e)

if __name__ == "__main__":
    repo = sys.argv[1]
    for n in [int(x) for x in sys.argv[2:]] or [5, 10]:
        one_batch(repo, n)
