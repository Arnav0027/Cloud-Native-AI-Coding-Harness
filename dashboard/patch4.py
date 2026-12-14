p = "src/App.jsx"
a = open(p).read()

if "ErrorBoundary" in a:
    print("App.jsx already updated")
else:
    old1 = ".then(r => r.json()).then(setRuns)"
    old2 = "const add = e => setEvents(prev => [...prev, { id: e.lastEventId, kind: e.type, data: JSON.parse(e.data) }]);"
    old3 = "export default function App() {"
    assert old1 in a and old2 in a and old3 in a, "App.jsx did not match: send me the file"
    a = a.replace(old1, ".then(r => r.json()).then(d => setRuns(Array.isArray(d) ? d : []))", 1)
    new2 = """let n = 0;
    const add = e => {
      try {
        const data = JSON.parse(e.data);
        setEvents(prev => [...prev, { id: e.lastEventId || "n" + n++, kind: e.type, data }]);
      } catch { /* ignore a malformed event */ }
    };"""
    a = a.replace(old2, new2, 1)
    a = a.replace(old3, "function Dashboard() {", 1)
    a += """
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
"""
    a = a.replace('import { useEffect, useRef, useState } from "react";', 'import { Component, useEffect, useRef, useState } from "react";', 1)
    open(p, "w").write(a)
    print("App.jsx updated")
