"""Run: uvicorn server:app --port 8000"""
import json, os, sqlite3, threading, time
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import agent

DB = "harness.db"
pool = ThreadPoolExecutor(max_workers=int(os.environ.get("HARNESS_WORKERS", "2")))
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])

def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c

with db() as c:
    c.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, repo TEXT, task TEXT,
        status TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER,
        ts REAL, kind TEXT, data TEXT);
    """)

class NewRun(BaseModel):
    repo: str
    task: str

def set_status(run_id, status):
    with db() as c:
        c.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))

def add_event(run_id, kind, data):
    with db() as c:
        c.execute("INSERT INTO events(run_id, ts, kind, data) VALUES(?,?,?,?)",
                  (run_id, time.time(), kind, json.dumps(data)))

def execute(run_id, repo, task):
    set_status(run_id, "running")
    try:
        agent.run(repo, task, lambda kind, data: add_event(run_id, kind, data))
        set_status(run_id, "done")
    except Exception as e:
        add_event(run_id, "error", {"message": str(e)})
        set_status(run_id, "failed")

@app.post("/runs")
def create_run(body: NewRun):
    with db() as c:
        cur = c.execute("INSERT INTO runs(repo, task, status, created) VALUES(?,?,?,?)",
                        (body.repo, body.task, "queued", time.time()))
        run_id = cur.lastrowid
    pool.submit(execute, run_id, body.repo, body.task)
    return {"id": run_id, "status": "queued"}

@app.get("/runs")
def list_runs():
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 50")]

@app.get("/runs/{run_id}")
def get_run(run_id: int):
    with db() as c:
        run = c.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not run:
            raise HTTPException(404, "no such run")
        events = [dict(e) | {"data": json.loads(e["data"])} for e in
                  c.execute("SELECT * FROM events WHERE run_id=? ORDER BY id", (run_id,))]
    return {**dict(run), "events": events}

@app.get("/runs/{run_id}/events")
def stream_events(run_id: int):
    def gen():
        last = 0
        while True:
            with db() as c:
                rows = c.execute("SELECT * FROM events WHERE run_id=? AND id>? ORDER BY id", (run_id, last)).fetchall()
                status = c.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()
            for r in rows:
                last = r["id"]
                yield f"id: {r['id']}\nevent: {r['kind']}\ndata: {r['data']}\n\n"
            if status is None or (status["status"] in ("done", "failed") and not rows):
                yield "event: end\ndata: {}\n\n"
                return
            time.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream")
