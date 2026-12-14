# Coding Agent Harness

A system that runs AI coding agents safely inside isolated Docker sandboxes, many at once, with a live dashboard that shows every step they take.

You give it a repository and a task (for example, "test_calc.py is failing, fix the bug"). An agent reads the code, runs the tests, edits files, re-runs the tests, and hands back a patch. Each job runs in its own container on a copy of the repo, so the original is never touched.

## Architecture

```
  React dashboard  <---- live events (SSE) ----  FastAPI server ---- SQLite
   (runs, traces,                                      |            (runs + events)
    terminal, diff)                              thread pool of
                                                 agent workers
                                                       |
                                    +------------------+------------------+
                                    |                  |                  |
                                 agent loop         agent loop         agent loop
                                    |                  |                  |
                               Docker sandbox     Docker sandbox     Docker sandbox
                              (own copy of repo,  (no network,       (1 CPU, 1 GB)
                               prebuilt image)     diff made inside)
```

- **Agent loop** (`agent.py`): the model picks a tool (`read_file`, `search`, `edit_file`, `run_command`), the harness runs it inside the sandbox, and the result goes back to the model. It stops when the model replies without a tool call, or after 20 steps.
- **Sandbox**: each run gets its own container with the network disconnected and CPU and memory limits. Git operations and the final diff are done inside the container, so repo code never runs on the host.
- **Prebuilt environment images**: dependencies are installed once into an image keyed by a hash of the repo's dependency files, and reused by every later run.
- **Server** (`server.py`): starts runs, records every step as an event in SQLite, and streams events to the browser with Server-Sent Events.
- **Dashboard** (`dashboard/`): lists runs and shows each step as a card, with command output in a terminal box and the final patch as a red/green diff.

## Measured results

All numbers are from one laptop (Ubuntu, Docker, 16 threads, about 12 GB free RAM).

**Environment setup, real repo (`psf/requests`)**

| Method | Time |
|---|---|
| Install dependencies on every run | about 9.3 s |
| Prebuilt per-repo image | about 0.6 s to a ready sandbox |

**Concurrency load test.** The LLM was replaced by a scripted fake with random 0.3 to 2 s delays, so the test measures the harness and Docker, not an API quota. Every run still starts a real container, copies the repo, runs pytest and edits a file.

| Runs at once | Finished | Wall time | Sandbox ready, median / max | Free RAM dip |
|---|---|---|---|---|
| 100 | 100, 0 failed | 21 s | 3.3 s / 6.8 s | about 1.6 GB |
| 150 | 150, 0 failed | 37 s | 6.9 s / 19.9 s | about 3 GB |
| 200 | 200, 0 failed | 43 s | 13.9 s / 30.3 s | about 3.5 GB |

What this shows:

- Startup stays under 5 s (median) up to about 100 concurrent runs. Beyond that, Docker's container creation becomes the bottleneck, while memory is not.
- At 150 runs the server crashed with `Too many open files`. The Linux default limit of 1024 was too low for that many concurrent subprocesses and connections. Raising it (`ulimit -n 65536`) fixed it.

## Evidence

A finished run in the dashboard: a local model (Qwen3.5 4B through Ollama, CPU only) fixing two bugs across two files. The tool calls, test output, the model's explanation and the final patch (red lines removed, green lines added) are all recorded and shown live.

![Dashboard showing a finished run](docs/dashboard.png)

The startup and load-test numbers above come from `bench.py` and `loadtest.py` in this repo, so they can be reproduced on any machine with Docker.

## Runs with a real local model

The harness also works with a real open model running on the same laptop, with no API key and no quota: Qwen3.5 4B through Ollama, on CPU only (15 GB RAM, no discrete GPU). Thinking mode is turned off and the context window is set to 16K so tool output fits.

| Task | Result |
|---|---|
| `toy`: one obvious bug in one file | fixed in 4 tool steps, 1 min 16 s |
| `toy2`: two bugs across two files (a skipped last item, and a discount calculation) | both fixed, all 3 tests pass, 8 tool steps, about 3 min 40 s |

Notes from these runs:

- Results vary between runs. Once the model fixed the discount bug inside `apply_discount`; another time it left that function alone and subtracted its result in `cart.py` instead. Both pass the tests, but the second leaves a misleading function name, so generated patches still need a human review.
- A 4B model on a CPU is slow, and it is not a good fit for hard tasks. These were small, deliberately simple test repos.

## Run it

Requirements: Docker, Python 3.12, Node 22.

```bash
# backend
python3 -m venv .venv && source .venv/bin/activate
pip install openai fastapi uvicorn
export LLM_API_KEY="your-key"        # any OpenAI-compatible endpoint
uvicorn server:app --port 8000

# dashboard (second terminal)
cd dashboard && npm install && npm run dev
```

Open http://localhost:5173, enter a repo path and a task, and click Start run. The default model is `gemini-3.5-flash-lite` through Google's OpenAI-compatible endpoint; set `MODEL` and `LLM_BASE_URL` to change it.

To use a local model instead (after `ollama pull qwen3.5:4b`, and with `OLLAMA_CONTEXT_LENGTH=16384` set for the Ollama service):

```bash
LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama MODEL=qwen3.5:4b \
REASONING_EFFORT=none LLM_TEMPERATURE=0.2 LLM_TIMEOUT=600 uvicorn server:app --port 8000
```

Command line only: `python agent.py ./toy "test_calc.py is failing. Fix the bug in calc.py."` writes `patch.diff`.

Load test (no API key needed):

```bash
ulimit -n 65536
FAKE_LLM=1 HARNESS_WORKERS=250 uvicorn server:app --port 8000 --no-access-log
python loadtest.py ./toy 100 150 200     # in a second terminal
python bench.py ./toy                    # sandbox startup breakdown
```

## Research papers

This project is a small engineering implementation, not a research contribution. It is closest to these three papers:

- **[SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering](https://arxiv.org/pdf/2405.15793)** (Yang et al., NeurIPS 2024). Gives the model a small set of structured actions for editing files and running commands. The four tools in `agent.py` (`read_file`, `search`, `edit_file`, `run_command`) follow this idea.
- **[OpenHands: An Open Platform for AI Software Developers as Generalist Agents](https://arxiv.org/pdf/2407.16741)** (Wang et al., 2024). An open platform where agents work inside sandboxed containers and the interface shows their actions. The sandbox-per-run design and the live dashboard here are a much smaller version of that setup.
- **[Agentless: Demystifying LLM-based Software Engineering Agents](https://arxiv.org/pdf/2407.01489)** (Xia et al., 2024). Argues that a fixed localise-repair-validate pipeline can compete with a free-running agent loop. A useful contrast to the plain agent loop used here.

This project has not been evaluated on the SWE-bench benchmark, so it makes no claims about benchmark scores.

## Limitations and next steps

- Sandboxes are local Docker containers, not a cloud service.
- The concurrency test uses a simulated LLM. Real runs are limited by the model provider's rate limits.
- The dashboard shows each tool call and any narration the model writes between steps. Hidden model "thinking" is turned off for the local model, so it is not shown.
- Repository caching (one cached clone per repo) is not built yet; repos are copied from local disk.
- Idea for the startup slowdown past 100 runs: keep a pool of pre-started containers.
- Dependency installation currently handles `requirements.txt` and `pyproject.toml` Python projects only.

## Files

| File | Purpose |
|---|---|
| `agent.py` | agent loop, sandbox setup, prebuilt images, fake LLM mode |
| `server.py` | API, event log, live event stream |
| `bench.py` | sandbox startup timing |
| `loadtest.py` | concurrency load test |
| `dashboard/` | React control plane |
| `toy/`, `toy2/` | tiny test repos with deliberate bugs (one file, two files) |
| `docs/` | dashboard screenshot |
