import { Component, useEffect, useRef, useState } from "react";

const API = "http://localhost:8000";

function Diff({ patch }) {
  return (
    <pre className="diff">
      {patch.split("\n").map((line, i) => {
        const cls = line.startsWith("+") && !line.startsWith("+++") ? "add"
          : line.startsWith("-") && !line.startsWith("---") ? "del"
          : line.startsWith("@@") ? "hunk" : "";
        return <div key={i} className={cls}>{line || " "}</div>;
      })}
    </pre>
  );
}

function Event({ ev }) {
  const d = ev.data;
  if (ev.kind === "status") return <div className="status">{d.message}</div>;
  if (ev.kind === "message") return <div className="card message"><b>Agent</b><p>{d.text}</p></div>;
  if (ev.kind === "error") return <div className="card error"><b>Error</b><p>{d.message}</p></div>;
  if (ev.kind === "diff") return <div className="card"><b>Generated patch</b><Diff patch={d.patch || "(no changes)"} /></div>;
  if (ev.kind === "tool") {
    const args = typeof d.args === "string" ? d.args : JSON.stringify(d.args, null, 2);
    return (
      <div className="card">
        <b>Step {d.step}: {d.name}</b>
        <pre className="args">{args}</pre>
        <pre className="terminal">{d.result}</pre>
      </div>
    );
  }
  return null;
}

function Dashboard() {
  const [runs, setRuns] = useState([]);
  const [selected, setSelected] = useState(null);
  const [events, setEvents] = useState([]);
  const [repo, setRepo] = useState("");
  const [task, setTask] = useState("");
  const [err, setErr] = useState("");
  const bottom = useRef(null);

  const loadRuns = () =>
    fetch(`${API}/runs`).then(r => r.json()).then(d => setRuns(Array.isArray(d) ? d : [])).catch(() => setErr("Cannot reach the server at " + API));

  useEffect(() => {
    loadRuns();
    const t = setInterval(loadRuns, 3000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (selected == null) return;
    setEvents([]);
    const es = new EventSource(`${API}/runs/${selected}/events`);
    let n = 0;
    const add = e => {
      try {
        const data = JSON.parse(e.data);
        setEvents(prev => [...prev, { id: e.lastEventId || "n" + n++, kind: e.type, data }]);
      } catch { /* ignore a malformed event */ }
    };
    ["status", "tool", "message", "diff", "error"].forEach(k => es.addEventListener(k, add));
    es.addEventListener("end", () => { es.close(); loadRuns(); });
    es.onerror = () => es.close();
    return () => es.close();
  }, [selected]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [events]);

  const start = async e => {
    e.preventDefault();
    setErr("");
    try {
      const r = await fetch(`${API}/runs`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo, task }),
      });
      const run = await r.json();
      setSelected(run.id);
      loadRuns();
    } catch { setErr("Could not start the run. Is the server running?"); }
  };

  const current = runs.find(r => r.id === selected);

  return (
    <div className="app">
      <aside>
        <h2>Agent Harness</h2>
        <form onSubmit={start}>
          <input placeholder="Repo path, e.g. /home/you/harness/toy" value={repo} onChange={e => setRepo(e.target.value)} required />
          <textarea placeholder="Task for the agent" value={task} onChange={e => setTask(e.target.value)} required rows={3} />
          <button>Start run</button>
        </form>
        {err && <p className="err">{err}</p>}
        <ul>
          {runs.map(r => (
            <li key={r.id} className={r.id === selected ? "active" : ""} onClick={() => setSelected(r.id)}>
              <span className={"badge " + r.status}>{r.status}</span>
              <span>#{r.id} {r.task.slice(0, 40)}</span>
            </li>
          ))}
        </ul>
      </aside>
      <main>
        {selected == null ? <p className="empty">Start a run or pick one from the list.</p> : (
          <>
            <h3>Run #{selected} {current && <span className={"badge " + current.status}>{current.status}</span>}</h3>
            {current && <p className="task">{current.task}</p>}
            {events.map(ev => <Event key={ev.id} ev={ev} />)}
            <div ref={bottom} />
          </>
        )}
      </main>
    </div>
  );
}

class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div style={{ padding: 24 }}>
        <h3>The dashboard hit an error</h3>
        <pre className="terminal">{String(this.state.error && this.state.error.stack || this.state.error)}</pre>
        <button onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}

export default function App() {
  return <ErrorBoundary><Dashboard /></ErrorBoundary>;
}
