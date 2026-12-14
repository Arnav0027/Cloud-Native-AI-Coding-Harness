# Coding Agent Harness

Runs AI coding agents safely inside isolated Docker sandboxes, many at once, with a live dashboard that shows every step they take.

You give it a repository and a task (for example, "test_calc.py is failing, fix the bug"). An agent reads the code, runs the tests, edits files, re-runs the tests, and hands back a patch. Each job runs in its own container on a copy of the repo, so the original is never touched.

## Highlights

- Built a harness that runs AI coding agents in isolated Docker sandboxes (no network, CPU and memory limits, all work done on a copy of the repo). Load-tested with a simulated LLM: 100+ concurrent runs completed with zero failures on a single laptop.
- Engineered an autonomous agent loop covering repository analysis, code edits, test runs and patch delivery. It works with a cloud API model and with a local open model (CPU only).
- Cut sandbox setup from about 9 s to under 1 s with prebuilt per-repo images. Median sandbox startup was 3.3 s with 100 runs starting at once. Found and fixed an open-file-limit crash that appeared at 150 concurrent runs.
- Built a FastAPI event log and a React dashboard that stream tool calls, terminal output, the model's explanations and the final diff live.

## Evidence

A finished run in the dashboard: a local model (Qwen3.5 4B through Ollama, CPU only) fixing two bugs across two files. The tool calls, test output, the model's explanation and the final patch (red lines removed, green lines added) are all recorded and shown live.

![Dashboard showing a finished run](docs/dashboard.png)

## How it works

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

Numbers are from one laptop (Ubuntu, Docker, 16 threads, about 12 GB free RAM).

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

- Median startup stays under 5 s up to about 100 concurrent runs. Beyond that, Docker's container creation becomes the bottleneck, while memory does not.
- At 150 runs the server first crashed with `Too many open files`. The Linux default limit of 1024 was too low for that many concurrent subprocesses and connections. Raising it (`ulimit -n 65536`) fixed it.

## Runs with a real local model

The harness also works with a real open model on the same laptop, with no API key and no quota: Qwen3.5 4B through Ollama, on CPU only (15 GB RAM, no discrete GPU). Thinking mode is turned off and the context window is set to 16K so tool output fits.

| Task | Result |
|---|---|
| `toy`: one obvious bug in one file | fixed in 4 tool steps, 1 min 16 s |
| `toy2`: two bugs across two files (a skipped last item, and a discount calculation) | both fixed, all 3 tests pass, 8 tool steps, about 3 min 40 s |

- Results vary between runs. Once the model fixed the discount bug inside `apply_discount`; another time it left that function alone and subtracted its result in `cart.py` instead. Both pass the tests, but the second leaves a misleading function name, so generated patches still need a human review.
- A 4B model on a CPU is slow, and it is not a good fit for hard tasks. These were small, deliberately simple test repos.

## Quick start

Tested on Ubuntu 24.04.

### 1. Install the prerequisites

```bash
sudo apt update
sudo apt install -y docker.io python3-venv git curl
sudo usermod -aG docker $USER      # then log out and back in
docker run --rm hello-world        # checks that Docker works without sudo

# Node 22 for the dashboard
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
# close and reopen the terminal, then:
nvm install 22
```

### 2. Get the code and install the Python packages

```bash
git clone https://github.com/Arnav0027/coding-agent-harness.git
cd coding-agent-harness
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3a. Run with a cloud model

Create a free API key in Google AI Studio, then:

```bash
export LLM_API_KEY="your-key"
uvicorn server:app --port 8000
```

The default model is `gemini-3.5-flash-lite` through Google's OpenAI-compatible endpoint. Any OpenAI-compatible endpoint works if you set `MODEL` and `LLM_BASE_URL`.

### 3b. Or run with a local model (no API key)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3.5:4b

# larger context window, so tool output fits
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment="OLLAMA_CONTEXT_LENGTH=16384"\n' | sudo tee /etc/systemd/system/ollama.service.d/override.conf
sudo systemctl daemon-reload
sudo systemctl restart ollama

LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama MODEL=qwen3.5:4b \
REASONING_EFFORT=none LLM_TEMPERATURE=0.2 LLM_TIMEOUT=600 \
uvicorn server:app --port 8000
```

### 4. Start the dashboard (second terminal)

```bash
cd coding-agent-harness/dashboard
npm install
npm run dev
```

Open http://localhost:5173, enter a repo path and a task, and click Start run.

### 5. Command line only

```bash
python agent.py ./toy "test_calc.py is failing. Fix the bug in calc.py."
cat patch.diff
```

### 6. Benchmarks and load test

```bash
python bench.py ./toy              # sandbox startup breakdown (first run builds the image)

# load test with a simulated LLM: no API key, no quota
ulimit -n 65536
FAKE_LLM=1 HARNESS_WORKERS=250 uvicorn server:app --port 8000 --no-access-log
# in a second terminal, with the virtual environment active:
python loadtest.py ./toy 100 150 200
docker ps -q | xargs -r docker rm -f     # remove any leftover sandboxes
```

The simulated LLM only knows how to fix `toy/`, so run the load test on that repo.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `LLM_API_KEY` | API key (any placeholder for a local model) | none |
| `LLM_BASE_URL` | OpenAI-compatible endpoint | Google's Gemini endpoint |
| `MODEL` | model name | `gemini-3.5-flash-lite` |
| `LLM_TIMEOUT` | seconds to wait for one model reply | 60 |
| `REASONING_EFFORT` | set to `none` to turn off hidden thinking | unset |
| `LLM_TEMPERATURE` | sampling temperature | model default |
| `HARNESS_WORKERS` | how many runs the server executes at once | 2 |
| `FAKE_LLM`, `FAKE_DELAY` | simulated LLM for load tests, and its max delay in seconds | off, 2 |

## Research papers

This project is a small engineering implementation, for which i have referred to these papers:

- **[SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering](https://arxiv.org/pdf/2405.15793)**.
- **[OpenHands: An Open Platform for AI Software Developers as Generalist Agents](https://arxiv.org/pdf/2407.16741)**.
- **[Agentless: Demystifying LLM-based Software Engineering Agents](https://arxiv.org/pdf/2407.01489)**.


## Limitations and next steps

- Sandboxes are local Docker containers, not a cloud service.
- The concurrency test uses a simulated LLM. Real runs are limited by the model provider's rate limits, or by CPU speed for a local model.
- The dashboard shows each tool call and any narration the model writes between steps. Hidden model "thinking" is turned off for the local model, so it is not shown.
- Repository caching (one cached clone per repo) is not built yet; repos are copied from local disk.
- Idea for the startup slowdown past 100 runs: keep a pool of pre-started containers.
- Dependency installation handles `requirements.txt` and `pyproject.toml` Python projects only.
- The server has no login, so run it on a trusted machine only.

## Files

| File | Purpose |
|---|---|
| `agent.py` | agent loop, sandbox setup, prebuilt images, simulated LLM mode |
| `server.py` | API, event log, live event stream |
| `bench.py` | sandbox startup timing |
| `loadtest.py` | concurrency load test |
| `dashboard/` | React dashboard |
| `toy/`, `toy2/` | tiny test repos with deliberate bugs (one file, two files) |
| `requirements.txt` | Python packages |
| `docs/` | dashboard screenshot |
