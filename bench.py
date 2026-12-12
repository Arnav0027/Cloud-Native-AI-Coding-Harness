"""Measure sandbox startup. Usage: python bench.py <repo_path>"""
import sys, time
import agent

repo = sys.argv[1]
GIT = "git -c safe.directory=/work -c user.name=a -c user.email=a@a"

def timed(label, fn):
    t = time.perf_counter()
    result = fn()
    print(f"  {label:<20}{time.perf_counter() - t:6.2f}s")
    return result

for i in range(3):
    print(f"Run {i + 1}")
    start = time.perf_counter()
    image = timed("image check", lambda: agent.ensure_image(repo, print))
    box = timed("container start", lambda: agent.sh("docker", "run", "-d", "--memory", "1g", "--cpus", "1", image, "sleep", "3600").stdout.strip())
    try:
        timed("copy repo", lambda: agent.sh("docker", "cp", repo.rstrip("/") + "/.", f"{box}:/work"))
        timed("cut network", lambda: agent.sh("docker", "network", "disconnect", "bridge", box))
        timed("git baseline", lambda: agent.in_box(box, f"git config --global --add safe.directory /work && ([ -d .git ] || git init -q) && {GIT} add -A && {GIT} commit -qm base --allow-empty"))
        print(f"  {'READY IN':<20}{time.perf_counter() - start:6.2f}s")
    finally:
        agent.sh("docker", "rm", "-f", box)
