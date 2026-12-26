import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, BarChart3, Bell, BookOpen, ChevronRight, FileText, Gauge,
  LayoutDashboard, LogOut, Menu, MonitorCog, Search, Settings, ShieldAlert, X,
} from "lucide-react";
import { api, errorMessage } from "./api";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

type User = { id: number; name: string; email: string };

function Login({ onLogin }: { onLogin: (token: string, user: User) => void }) {
  const [register, setRegister] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const endpoint = register ? "/api/v1/auth/register" : "/api/v1/auth/login";
      const { data } = await api.post(endpoint, { name, email, password });
      localStorage.setItem("token", data.access_token);
      onLogin(data.access_token, data.user);
      navigate("/");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="auth-page">
      <section className="auth-card">
        <div className="brand-mark"><ShieldAlert size={28} /></div>
        <h1>Support Analyzer</h1>
        <p>{register ? "Create your workspace account" : "Sign in to your workspace"}</p>
        {error && <div className="alert error">{error}</div>}
        <form onSubmit={submit}>
          {register && <label>Full name<input value={name} onChange={e => setName(e.target.value)} required /></label>}
          <label>Email address<input type="email" value={email} onChange={e => setEmail(e.target.value)} required /></label>
          <label>Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={8} required /></label>
          <button className="primary" disabled={busy}>{busy ? "Please wait..." : register ? "Create account" : "Sign in"}</button>
        </form>
        <button className="link-button" onClick={() => setRegister(!register)}>
          {register ? "Already have an account? Sign in" : "New here? Create an account"}
        </button>
      </section>
    </main>
  );
}

const navItems = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/logs", label: "Log Analyzer", icon: BarChart3 },
  { to: "/assistant", label: "AI Troubleshooter", icon: Activity },
  { to: "/knowledge", label: "Knowledge Base", icon: BookOpen },
  { to: "/monitor", label: "API Monitoring", icon: MonitorCog },
  { to: "/incidents", label: "Incidents", icon: ShieldAlert },
  { to: "/reports", label: "Reports", icon: FileText },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Shell({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  return (
    <div className="app-shell">
      <aside className={open ? "sidebar open" : "sidebar"}>
        <div className="sidebar-brand"><div className="brand-mark small"><ShieldAlert size={20} /></div><span>Support Analyzer</span></div>
        <nav>
          {navItems.map(item => (
            <Link key={item.to} to={item.to} onClick={() => setOpen(false)}
              className={location.pathname === item.to ? "nav-item active" : "nav-item"}>
              <item.icon size={18} /><span>{item.label}</span>
            </Link>
          ))}
        </nav>
        <button className="nav-item logout" onClick={onLogout}><LogOut size={18} /><span>Logout</span></button>
      </aside>
      {open && <button className="sidebar-overlay" aria-label="Close navigation" onClick={() => setOpen(false)} />}
      <main className="main-content">
        <header className="topbar">
          <button className="icon-button menu-button" onClick={() => setOpen(true)}><Menu size={20} /></button>
          <div className="search-box"><Search size={17} /><input placeholder="Search workspace" /></div>
          <div className="top-actions"><button className="icon-button"><Bell size={19} /></button><div className="avatar">{user.name.slice(0, 1).toUpperCase()}</div></div>
        </header>
        <div className="page">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/logs" element={<Logs />} />
            <Route path="/logs/:id" element={<AnalysisDetails />} />
            <Route path="/assistant" element={<Assistant />} />
            <Route path="/knowledge" element={<Knowledge />} />
            <Route path="/monitor" element={<Monitor />} />
            <Route path="/incidents" element={<Incidents />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/settings" element={<SettingsPage user={user} />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) {
  return <div className="page-header"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{action}</div>;
}

function Dashboard() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get("/api/v1/dashboard").then(r => setData(r.data)).catch(e => setError(errorMessage(e)));
  }, []);
  if (error) return <div className="alert error">{error}</div>;
  if (!data) return <div className="loading">Loading dashboard...</div>;
  const distribution = Object.entries(data.error_distribution).map(([name, value]) => ({ name, value }));
  const severity = Object.entries(data.incident_severity).map(([name, value]) => ({ name, value }));
  return (
    <>
      <PageHeader title="Dashboard" subtitle="Operational overview and recent investigations" />
      <div className="metric-grid">
        <Metric label="Log files analysed" value={data.total_log_files} icon={<FileText />} />
        <Metric label="Errors detected" value={data.total_errors} icon={<ShieldAlert />} />
        <Metric label="Critical incidents" value={data.critical_incidents} icon={<Activity />} />
        <Metric label="Resolved incidents" value={data.resolved_incidents} icon={<Gauge />} />
        <Metric label="API availability" value={`${data.api_availability}%`} icon={<MonitorCog />} />
      </div>
      <div className="chart-grid">
        <section className="card">
          <h3>Error trend</h3>
          <div className="chart"><ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.error_trends}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="bucket" /><YAxis /><Tooltip /><Legend /><Line type="monotone" dataKey="count" stroke="#2563eb" strokeWidth={2} /></LineChart>
          </ResponsiveContainer></div>
        </section>
        <section className="card">
          <h3>Error distribution</h3>
          <div className="chart"><ResponsiveContainer width="100%" height="100%">
            <PieChart><Pie data={distribution} dataKey="value" nameKey="name" innerRadius={45} outerRadius={78} fill="#2563eb" label /><Tooltip /></PieChart>
          </ResponsiveContainer></div>
        </section>
        <section className="card wide">
          <h3>Incident severity</h3>
          <div className="chart"><ResponsiveContainer width="100%" height="100%">
            <BarChart data={severity}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="value" fill="#1e40af" radius={[4,4,0,0]} /></BarChart>
          </ResponsiveContainer></div>
        </section>
        <section className="card wide">
          <h3>Recent investigations</h3>
          {data.recent_investigations.length ? data.recent_investigations.map((item: any) =>
            <Link className="activity-row" key={item.id} to={`/logs/${item.id}`}><span>{item.summary}</span><ChevronRight size={16} /></Link>
          ) : <Empty message="No investigations yet" />}
        </section>
      </div>
    </>
  );
}

function Metric({ label, value, icon }: { label: string; value: any; icon: React.ReactNode }) {
  return <section className="metric-card"><div className="metric-icon">{icon}</div><div><p>{label}</p><strong>{value}</strong></div></section>;
}

function Logs() {
  const [logs, setLogs] = useState<any[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const load = () => api.get("/api/v1/logs").then(r => setLogs(r.data.items)).catch(e => setError(errorMessage(e)));
  useEffect(() => { load(); }, []);
  const upload = async () => {
    if (!file) return;
    setBusy(true); setError("");
    try {
      const form = new FormData(); form.append("file", file);
      const { data } = await api.post("/api/v1/logs/upload", form);
      const analysis = await api.post("/api/v1/analysis/run", { log_file_id: data.id });
      load(); navigate(`/logs/${analysis.data.id}`);
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  };
  return <>
    <PageHeader title="Log Analyzer" subtitle="Upload and analyse application logs" />
    {error && <div className="alert error">{error}</div>}
    <section className="card upload-card">
      <input type="file" accept=".log,.txt,.json,.csv" onChange={e => setFile(e.target.files?.[0] || null)} />
      <button className="primary" onClick={upload} disabled={!file || busy}>{busy ? "Processing..." : "Upload & analyse"}</button>
    </section>
    <section className="card table-card">
      <h3>Uploaded logs</h3>
      {logs.length ? <div className="table-wrap"><table><thead><tr><th>File</th><th>Size</th><th>Status</th><th>Date</th><th></th></tr></thead>
        <tbody>{logs.map(log => <tr key={log.id}><td>{log.filename}</td><td>{Math.max(1, Math.round(log.file_size / 1024))} KB</td><td><span className="badge">{log.status}</span></td><td>{new Date(log.created_at).toLocaleString()}</td><td><span>{log.entry_count} entries</span></td></tr>)}</tbody></table></div> : <Empty message="No log files uploaded" />}
    </section>
  </>;
}

function AnalysisDetails() {
  const id = window.location.pathname.split("/").pop();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get(`/api/v1/analysis/${id}`).then(r => setData(r.data)).catch(e => setError(errorMessage(e)));
  }, [id]);
  if (error) return <div className="alert error">{error}</div>;
  if (!data) return <div className="loading">Loading analysis...</div>;
  const ai = data.ai_analysis || {};
  return <>
    <PageHeader title="Analysis Details" subtitle={ai.category || "Investigation"} action={<button className="primary" onClick={() => downloadReport(id!, "pdf")}>Download PDF</button>} />
    <div className="detail-grid">
      <section className="card"><h3>Problem summary</h3><p>{ai.problem_summary || data.summary}</p><span className="badge">{ai.confidence || "Low"} confidence</span></section>
      <section className="card"><h3>Observed evidence</h3><List items={ai.observed_evidence} /></section>
      <section className="card"><h3>Potential root causes</h3><List items={ai.potential_root_causes} /></section>
      <section className="card"><h3>Recommendations</h3><List items={ai.recommendations} /></section>
      <section className="card"><h3>Validation steps</h3><List items={ai.validation_steps} /></section>
      <section className="card"><h3>Log statistics</h3><pre>{JSON.stringify(data.statistics, null, 2)}</pre></section>
    </div>
  </>;
}

function Assistant() {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!question.trim()) return;
    setBusy(true); setError("");
    try {
      const { data } = await api.post("/api/v1/assistant/chat", { question });
      setMessages(prev => [...prev, { question, answer: data.answer, references: data.references }]);
      setQuestion("");
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  };
  return <>
    <PageHeader title="AI Troubleshooter" subtitle="Evidence-based guided investigation" />
    {error && <div className="alert error">{error}</div>}
    <section className="chat-card card">
      <div className="chat-messages">
        {!messages.length && <Empty message="Ask why an application, API or database is failing" />}
        {messages.map((message, index) => <div className="chat-turn" key={index}>
          <div className="chat-question">{message.question}</div>
          <div className="chat-answer"><strong>{message.answer.problem_summary}</strong><List items={message.answer.recommendations} />
            {message.references?.length > 0 && <small>Retrieved sources: {message.references.map((r: any) => r.title).join(", ")}</small>}
          </div>
        </div>)}
      </div>
      <form className="chat-form" onSubmit={send}>
        <input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Describe the issue or ask a troubleshooting question..." />
        <button className="primary" disabled={busy}>{busy ? "Investigating..." : "Send"}</button>
      </form>
    </section>
  </>;
}

function Knowledge() {
  const [documents, setDocuments] = useState<any[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<any[]>([]);
  const [error, setError] = useState("");
  const load = () => api.get("/api/v1/knowledge").then(r => setDocuments(r.data.items)).catch(e => setError(errorMessage(e)));
  useEffect(() => { load(); }, []);
  const upload = async () => {
    if (!file) return;
    const form = new FormData(); form.append("file", file); form.append("title", title);
    try { await api.post("/api/v1/knowledge/upload", form); setFile(null); setTitle(""); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  const search = async () => {
    if (!query.trim()) return;
    try { const r = await api.post("/api/v1/knowledge/search", { query }); setResults(r.data.items); }
    catch (e) { setError(errorMessage(e)); }
  };
  const remove = async (id: number) => {
    if (!confirm("Delete this document?")) return;
    try { await api.delete(`/api/v1/knowledge/${id}`); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  return <>
    <PageHeader title="Knowledge Base" subtitle="Technical documentation for RAG retrieval" />
    {error && <div className="alert error">{error}</div>}
    <div className="detail-grid">
      <section className="card">
        <h3>Upload document</h3>
        <div className="form-stack"><input placeholder="Document title" value={title} onChange={e => setTitle(e.target.value)} />
          <input type="file" accept=".pdf,.txt,.md" onChange={e => setFile(e.target.files?.[0] || null)} />
          <button className="primary" onClick={upload} disabled={!file}>Upload</button></div>
      </section>
      <section className="card">
        <h3>Semantic search</h3>
        <div className="inline-form"><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search documentation" /><button className="primary" onClick={search}>Search</button></div>
        {results.map((r, i) => <div className="activity-row" key={i}><span><strong>{r.title}</strong><small>{r.text.slice(0, 180)}...</small></span><b>{Math.round(r.score * 100)}%</b></div>)}
      </section>
    </div>
    <section className="card table-card"><h3>Documents</h3>
      {documents.length ? <div className="table-wrap"><table><thead><tr><th>Title</th><th>Filename</th><th>Chunks</th><th></th></tr></thead><tbody>
        {documents.map(d => <tr key={d.id}><td>{d.title}</td><td>{d.filename}</td><td>{d.chunk_count}</td><td><button className="danger-button" onClick={() => remove(d.id)}>Delete</button></td></tr>)}
      </tbody></table></div> : <Empty message="No knowledge documents" />}
    </section>
  </>;
}

function Monitor() {
  const [endpoints, setEndpoints] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [method, setMethod] = useState("GET");
  const [error, setError] = useState("");
  const load = async () => {
    const [e, h] = await Promise.all([api.get("/api/v1/monitor/endpoints"), api.get("/api/v1/monitor/history")]);
    setEndpoints(e.data.items); setHistory(h.data.items);
  };
  useEffect(() => { load().catch(e => setError(errorMessage(e))); }, []);
  const add = async () => {
    try { await api.post("/api/v1/monitor/endpoints", { name, url, method, timeout_seconds: 10 }); setName(""); setUrl(""); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  const check = async (id: number) => {
    try { await api.post(`/api/v1/monitor/check/${id}`); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  return <>
    <PageHeader title="API Monitoring" subtitle="Authorized endpoint health checks" />
    {error && <div className="alert error">{error}</div>}
    <section className="card form-card"><div className="inline-form">
      <input placeholder="Endpoint name" value={name} onChange={e => setName(e.target.value)} />
      <input placeholder="https://api.example.com/health" value={url} onChange={e => setUrl(e.target.value)} />
      <select value={method} onChange={e => setMethod(e.target.value)}><option>GET</option><option>POST</option></select>
      <button className="primary" onClick={add} disabled={!name || !url}>Register</button>
    </div></section>
    <section className="card table-card"><h3>Endpoints</h3>
      {endpoints.length ? <div className="table-wrap"><table><thead><tr><th>Name</th><th>URL</th><th>Method</th><th>Latest</th><th></th></tr></thead><tbody>
        {endpoints.map(e => <tr key={e.id}><td>{e.name}</td><td>{e.url}</td><td>{e.method}</td><td>{e.latest ? `${e.latest.status_code || "-"} · ${e.latest.response_time_ms} ms` : "Not checked"}</td><td><button className="secondary" onClick={() => check(e.id)}>Check now</button></td></tr>)}
      </tbody></table></div> : <Empty message="No API endpoints registered" />}
    </section>
    <section className="card table-card"><h3>Recent history</h3>
      {history.length ? <div className="table-wrap"><table><thead><tr><th>Status</th><th>Response time</th><th>Result</th><th>Checked</th></tr></thead><tbody>
        {history.map(h => <tr key={h.id}><td>{h.status_code || "-"}</td><td>{h.response_time_ms} ms</td><td><span className={h.success ? "badge success" : "badge danger"}>{h.success ? "Success" : "Failure"}</span></td><td>{new Date(h.checked_at).toLocaleString()}</td></tr>)}
      </tbody></table></div> : <Empty message="No health checks yet" />}
    </section>
  </>;
}

function Incidents() {
  const [incidents, setIncidents] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState("Medium");
  const [error, setError] = useState("");
  const load = () => api.get("/api/v1/incidents").then(r => setIncidents(r.data.items)).catch(e => setError(errorMessage(e)));
  useEffect(() => { load(); }, []);
  const create = async () => {
    try { await api.post("/api/v1/incidents", { title, description, severity, status: "Open" }); setTitle(""); setDescription(""); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  const updateStatus = async (item: any, status: string) => {
    try { await api.put(`/api/v1/incidents/${item.id}`, { ...item, status }); load(); }
    catch (e) { setError(errorMessage(e)); }
  };
  const remove = async (id: number) => {
    if (!confirm("Delete this incident?")) return;
    try { await api.delete(`/api/v1/incidents/${id}`); load(); } catch (e) { setError(errorMessage(e)); }
  };
  return <>
    <PageHeader title="Incident Management" subtitle="Track, investigate and resolve incidents" />
    {error && <div className="alert error">{error}</div>}
    <section className="card form-card"><div className="form-row">
      <input placeholder="Incident title" value={title} onChange={e => setTitle(e.target.value)} />
      <input placeholder="Description" value={description} onChange={e => setDescription(e.target.value)} />
      <select value={severity} onChange={e => setSeverity(e.target.value)}><option>Low</option><option>Medium</option><option>High</option><option>Critical</option></select>
      <button className="primary" onClick={create} disabled={!title || !description}>Create incident</button>
    </div></section>
    <section className="card table-card"><h3>Incidents</h3>
      {incidents.length ? <div className="table-wrap"><table><thead><tr><th>Title</th><th>Severity</th><th>Status</th><th>Created</th><th>Actions</th></tr></thead><tbody>
        {incidents.map(item => <tr key={item.id}><td><strong>{item.title}</strong><small>{item.description}</small></td><td><span className={`badge severity-${item.severity.toLowerCase()}`}>{item.severity}</span></td>
          <td><select value={item.status} onChange={e => updateStatus(item, e.target.value)}><option>Open</option><option>Investigating</option><option>Resolved</option><option>Closed</option></select></td>
          <td>{new Date(item.created_at).toLocaleString()}</td><td><button className="danger-button" onClick={() => remove(item.id)}>Delete</button></td></tr>)}
      </tbody></table></div> : <Empty message="No incidents created" />}
    </section>
  </>;
}

function Reports() {
  const [analyses, setAnalyses] = useState<any[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get("/api/v1/analysis").then(r => setAnalyses(r.data.items)).catch(e => setError(errorMessage(e)));
  }, []);
  return <>
    <PageHeader title="Reports" subtitle="Download troubleshooting reports" />
    {error && <div className="alert error">{error}</div>}
    <section className="card table-card">
      {analyses.length ? <div className="table-wrap"><table><thead><tr><th>Analysis</th><th>Summary</th><th>Date</th><th>Downloads</th></tr></thead><tbody>
        {analyses.map(a => <tr key={a.id}><td>#{a.id}</td><td>{a.summary}</td><td>{new Date(a.created_at).toLocaleString()}</td><td className="report-actions">
          <button className="secondary" onClick={() => downloadReport(a.id, "pdf")}>PDF</button>
          <button className="secondary" onClick={() => downloadReport(a.id, "csv")}>CSV</button>
          <button className="secondary" onClick={() => downloadReport(a.id, "json")}>JSON</button>
        </td></tr>)}
      </tbody></table></div> : <Empty message="Run an analysis to generate reports" />}
    </section>
  </>;
}

function SettingsPage({ user }: { user: User }) {
  return <>
    <PageHeader title="Settings" subtitle="Workspace and account settings" />
    <section className="card settings-card"><h3>Profile</h3><div className="settings-row"><span>Name</span><strong>{user.name}</strong></div><div className="settings-row"><span>Email</span><strong>{user.email}</strong></div></section>
    <section className="card settings-card"><h3>Environment</h3><p>The backend is using environment-based configuration. Configure database, CORS, Gemini or Groq credentials in the backend environment variables.</p></section>
  </>;
}

function List({ items }: { items?: string[] }) {
  if (!items?.length) return <p className="muted">No items identified.</p>;
  return <ul className="detail-list">{items.map((item, index) => <li key={index}>{item}</li>)}</ul>;
}

function Empty({ message }: { message: string }) {
  return <div className="empty-state"><Search size={22} /><p>{message}</p></div>;
}

async function downloadReport(id: string | number, format: "pdf" | "csv" | "json") {
  const response = await api.get(`/api/v1/reports/${id}/${format}`, { responseType: "blob" });
  const extension = format;
  const url = URL.createObjectURL(response.data);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `analysis-${id}.${extension}`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [token, setToken] = useState(localStorage.getItem("token"));
  const [user, setUser] = useState<User | null>(null);
  useEffect(() => {
    if (!token) return;
    api.get("/api/v1/auth/me").then(r => setUser(r.data)).catch(() => {
      localStorage.removeItem("token"); setToken(null);
    });
  }, [token]);
  const logout = () => { localStorage.removeItem("token"); setToken(null); setUser(null); };
  if (!token) return <Login onLogin={(newToken, newUser) => { setToken(newToken); setUser(newUser); }} />;
  if (!user) return <div className="loading auth-loading">Loading workspace...</div>;
  return <Shell user={user} onLogout={logout} />;
}
