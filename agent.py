"""Coding agent. CLI: python agent.py <repo_path> "<task>"  (importable: run(repo, task, emit))"""
import hashlib, json, os, subprocess, sys, time
from openai import OpenAI, RateLimitError, InternalServerError

MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")
client = OpenAI(
    timeout=float(os.getenv("LLM_TIMEOUT", "60")),
    api_key=os.environ.get("LLM_API_KEY", "missing"),
    base_url=os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
)
EXTRA = {}
if os.getenv("REASONING_EFFORT"):
    EXTRA["reasoning_effort"] = os.environ["REASONING_EFFORT"]
if os.getenv("LLM_TEMPERATURE"):
    EXTRA["temperature"] = float(os.environ["LLM_TEMPERATURE"])
DOCKERFILE = """FROM python:3.12-slim
RUN apt-get update && apt-get install -y git && pip install pytest
ENV PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS="-p no:cacheprovider"
"""

def sh(*cmd, stdin=None):
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, errors="replace")

def in_box(box, command, stdin=None):
    r = sh("docker", "exec", "-i", "-w", "/work", box, "timeout", "60", "bash", "-c", command, stdin=stdin)
    return r.returncode, (r.stdout + r.stderr)

def tool(name, desc, *args):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {a: {"type": "string"} for a in args}, "required": list(args)}}}

TOOLS = [
    tool("read_file", "Read a file", "path"),
    tool("search", "Search the repo for a regex", "pattern"),
    tool("edit_file", "Replace text that occurs exactly once. Empty 'old' creates or overwrites the file", "path", "old", "new"),
    tool("run_command", "Run a shell command, e.g. tests", "command"),
]

def q(s):
    return "'" + s.replace("'", "'\\''") + "'"

def run_tool(box, name, a):
    if name == "read_file":
        return in_box(box, f"cat -- {q(a['path'])}")[1]
    if name == "search":
        return in_box(box, f"grep -rnI --exclude-dir=.git -e {q(a['pattern'])} .")[1]
    if name == "run_command":
        code, out = in_box(box, a["command"])
        return f"exit code {code}\n{out[-8000:]}"
    if name == "edit_file":
        text = a["new"]
        if a["old"]:
            code, current = in_box(box, f"cat -- {q(a['path'])}")
            if code or current.count(a["old"]) != 1:
                return "Error: 'old' must occur exactly once in an existing file"
            text = current.replace(a["old"], a["new"])
        code, out = in_box(box, f"cat > {q(a['path'])}", stdin=text)
        return out if code else "ok"
    return "Error: unknown tool"

import random
from types import SimpleNamespace

FAKE = os.getenv("FAKE_LLM") == "1"

def fake_llm(messages):
    """Scripted stand-in for the LLM, for load tests. Fixes the toy repo's bug."""
    time.sleep(random.uniform(0.3, float(os.getenv("FAKE_DELAY", "2"))))
    step = sum(1 for m in messages if m.get("role") == "assistant")
    script = [
        ("run_command", {"command": "pytest"}),
        ("search", {"pattern": "def add"}),
        ("read_file", {"path": "calc.py"}),
        ("edit_file", {"path": "calc.py", "old": "return a - b", "new": "return a + b"}),
        ("run_command", {"command": "pytest"}),
    ]
    if step >= len(script):
        data = {"role": "assistant", "content": "Fixed the bug (fake LLM)."}
        calls = None
    else:
        name, args = script[step]
        call = {"id": f"call_{step}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)}}
        data = {"role": "assistant", "content": None, "tool_calls": [call]}
        calls = [SimpleNamespace(id=call["id"], function=SimpleNamespace(name=name, arguments=call["function"]["arguments"]))]
    msg = SimpleNamespace(content=data["content"], tool_calls=calls, model_dump=lambda exclude_none=True: data)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

def ask(messages):
    if FAKE:
        return fake_llm(messages)
    for attempt in range(5):
        try:
            return client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, **EXTRA)
        except (RateLimitError, InternalServerError):
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("LLM still rate limited or unavailable. Check your quota.")

DEP_FILES = ["requirements.txt", "pyproject.toml", "setup.py", "setup.cfg"]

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
        "FROM harness\nWORKDIR /work\nCOPY . /work\n"
        "RUN (pip install -q -r requirements.txt || true); (pip install -q -e . || true)\n"
    )
    r = sh("docker", "build", "-t", tag, "-f", "-", os.path.abspath(repo), stdin=dockerfile)
    if r.returncode:
        raise RuntimeError("Environment build failed:\n" + r.stderr[-1500:])
    return tag

def run(repo, task, emit):
    """Run one agent. emit(kind, data) is called for every event. Returns the diff."""
    t0 = time.perf_counter()
    emit("status", {"message": "starting sandbox"})
    image = ensure_image(repo, emit)
    box = sh("docker", "run", "-d", "--memory", "1g", "--cpus", "1", image, "sleep", "3600").stdout.strip()
    try:
        sh("docker", "cp", os.path.abspath(repo) + "/.", f"{box}:/work")
        sh("docker", "network", "disconnect", "bridge", box)  # no internet for repo code
        in_box(box, "git config --global --add safe.directory /work")
        git = "git -c safe.directory=/work -c user.name=a -c user.email=a@a"
        code, out = in_box(box, f"([ -d .git ] || git init -q) && {git} add -A && {git} commit -qm base --allow-empty && {git} rev-parse HEAD")
        if code:
            raise RuntimeError(out)
        base = out.strip().splitlines()[-1]
        emit("status", {"message": f"sandbox ready in {time.perf_counter() - t0:.2f}s"})
        messages = [
            {"role": "system", "content": "You are a coding agent. Explore, make a minimal fix, run the tests, then reply with a short summary."},
            {"role": "user", "content": task},
        ]
        for step in range(20):
            msg = ask(messages).choices[0].message
            messages.append(msg.model_dump(exclude_none=True))
            if msg.content:
                emit("message", {"step": step, "text": msg.content})
            if not msg.tool_calls:
                break
            for call in msg.tool_calls:
                try:
                    args = json.loads(call.function.arguments)
                    result = run_tool(box, call.function.name, args)
                except (KeyError, ValueError) as e:
                    args, result = call.function.arguments, f"Error: bad arguments {e}"
                emit("tool", {"step": step, "name": call.function.name, "args": args, "result": result[:3000]})
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result[:8000]})
        diff = in_box(box, f"{git} add -A && {git} diff --cached {base}")[1]
        emit("diff", {"patch": diff})
        return diff
    finally:
        sh("docker", "rm", "-f", box)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    def show(kind, data):
        if kind == "tool":
            print(f"[{data['step']}] {data['name']} {json.dumps(data['args'])[:100]}")
        elif kind == "message":
            print("\n" + data["text"])
    try:
        patch = run(sys.argv[1], sys.argv[2], show)
    except RuntimeError as e:
        raise SystemExit(f"Error: {e}")
    open("patch.diff", "w").write(patch)
    print("\nSaved patch.diff")
