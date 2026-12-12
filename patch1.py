a = open("agent.py").read()
b = open("bench.py").read()

if "def ensure_image" not in a:
    a = a.replace("import json, os, subprocess, sys, time", "import hashlib, json, os, subprocess, sys, time", 1)

    func = '''DEP_FILES = ["requirements.txt", "pyproject.toml", "setup.py", "setup.cfg"]

def ensure_image(repo, emit):
    """One prebuilt image per repo dependency set. Built once, reused by every later run."""
    h = hashlib.sha256()
    for name in DEP_FILES:
        path = os.path.join(repo, name)
        if os.path.exists(path):
            h.update(name.encode())
            h.update(open(path, "rb").read())
    tag = "harness-" + h.hexdigest()[:12]
    if sh("docker", "image", "inspect", tag).returncode == 0:
        return tag
    emit("status", {"message": "building environment image (first time only)"})
    if sh("docker", "build", "-t", "harness", "-", stdin=DOCKERFILE).returncode:
        raise RuntimeError("Docker build failed. Is Docker running?")
    dockerfile = (
        "FROM harness\\nWORKDIR /work\\nCOPY . /work\\n"
        "RUN (pip install -q -r requirements.txt || true); (pip install -q -e . || true)\\n"
    )
    r = sh("docker", "build", "-t", tag, "-f", "-", os.path.abspath(repo), stdin=dockerfile)
    if r.returncode:
        raise RuntimeError("Environment build failed:\\n" + r.stderr[-1500:])
    return tag

'''
    a = a.replace("def run(repo, task, emit):", func + "def run(repo, task, emit):", 1)

    old = '''    emit("status", {"message": "starting sandbox"})
    if sh("docker", "build", "-t", "harness", "-", stdin=DOCKERFILE).returncode:
        raise RuntimeError("Docker build failed. Is Docker running?")
    box = sh("docker", "run", "-d", "--memory", "1g", "--cpus", "1", "harness", "sleep", "3600").stdout.strip()'''
    new = '''    t0 = time.perf_counter()
    emit("status", {"message": "starting sandbox"})
    image = ensure_image(repo, emit)
    box = sh("docker", "run", "-d", "--memory", "1g", "--cpus", "1", image, "sleep", "3600").stdout.strip()'''
    assert old in a, "agent.py did not match: send me the file"
    a = a.replace(old, new, 1)
    old2 = 'emit("status", {"message": "sandbox ready"})'
    assert old2 in a
    a = a.replace(old2, 'emit("status", {"message": f"sandbox ready in {time.perf_counter() - t0:.2f}s"})', 1)
    open("agent.py", "w").write(a)
    print("agent.py updated")
else:
    print("agent.py already updated")

old3 = 'timed("image check", lambda: agent.sh("docker", "build", "-t", "harness", "-", stdin=agent.DOCKERFILE))'
if old3 in b:
    b = b.replace(old3, 'image = timed("image check", lambda: agent.ensure_image(repo, print))', 1)
    b = b.replace('"--cpus", "1", "harness", "sleep"', '"--cpus", "1", image, "sleep"', 1)
    open("bench.py", "w").write(b)
    print("bench.py updated")
else:
    print("bench.py already updated or different")
