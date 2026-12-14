a = open("agent.py").read()

if "LLM_TIMEOUT" in a:
    print("agent.py already updated")
else:
    old_t = "    timeout=60,\n"
    old_c = "return client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)"
    marker = 'DOCKERFILE = """FROM python:3.12-slim'
    assert old_t in a and old_c in a and marker in a, "agent.py did not match: send me the file"
    a = a.replace(old_t, '    timeout=float(os.getenv("LLM_TIMEOUT", "60")),\n', 1)
    a = a.replace(old_c, "return client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, **EXTRA)", 1)
    extra = '''EXTRA = {}
if os.getenv("REASONING_EFFORT"):
    EXTRA["reasoning_effort"] = os.environ["REASONING_EFFORT"]
if os.getenv("LLM_TEMPERATURE"):
    EXTRA["temperature"] = float(os.environ["LLM_TEMPERATURE"])
'''
    a = a.replace(marker, extra + marker, 1)
    open("agent.py", "w").write(a)
    print("agent.py updated")
