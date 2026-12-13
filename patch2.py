a = open("agent.py").read()
s = open("server.py").read()

if "FAKE_LLM" not in a:
    fake = '''import random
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

'''
    assert "def ask(messages):\n" in a, "agent.py did not match: send me the file"
    a = a.replace("def ask(messages):\n", fake + "def ask(messages):\n    if FAKE:\n        return fake_llm(messages)\n", 1)
    open("agent.py", "w").write(a)
    print("agent.py updated")
else:
    print("agent.py already updated")

old_pool = 'ThreadPoolExecutor(max_workers=2)  # free LLM quotas are small; raise later'
if old_pool in s:
    s = s.replace(old_pool, 'ThreadPoolExecutor(max_workers=int(os.environ.get("HARNESS_WORKERS", "2")))', 1)
    s = s.replace("import json, sqlite3, threading, time", "import json, os, sqlite3, threading, time", 1)
    s = s.replace('c.executescript("""\n    CREATE TABLE IF NOT EXISTS runs', 'c.executescript("""\n    PRAGMA journal_mode=WAL;\n    CREATE TABLE IF NOT EXISTS runs', 1)
    open("server.py", "w").write(s)
    print("server.py updated")
else:
    print("server.py already updated or different")
