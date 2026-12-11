import { FormEvent, useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Action, call, Decision } from "./api";

const ACTIONS: Action[] = ["approve", "hold", "reject"];
const CLUE_NAMES: Record<string, string> = {
  ifsc_mismatch: "Bank branch outside supplier's region",
  contact_changed: "Contact details changed recently",
  urgent_tone: "Urgent tone",
  auth_failed: "Email authentication failed",
  logo_matches: "Logo and signature match",
};
const rupees = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
const supplierName = (d: Decision) =>
  typeof d.request.supplier === "string" ? d.request.supplier : d.request.supplier.name;

export default function App() {
  const [key, setKey] = useState(() => sessionStorage.getItem("key") ?? "");
  const [history, setHistory] = useState<Decision[]>([]);
  const [selected, setSelected] = useState<Decision | null>(null);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setHistory(await call<Decision[]>(key, "/decisions?limit=100"));
      setError("");
    } catch (e) {
      setHistory([]);
      setError((e as Error).message);
    }
  }, [key]);

  useEffect(() => {
    if (key) refresh();
  }, [key, refresh]);

  if (!key) {
    return (
      <main className="narrow">
        <h1>RiskAware</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const value = String(new FormData(e.currentTarget).get("key")).trim();
            sessionStorage.setItem("key", value);
            setKey(value);
          }}
        >
          <label>
            API key
            <input name="key" type="password" required />
          </label>
          <button>Sign in</button>
        </form>
      </main>
    );
  }

  const done = (d: Decision) => {
    setSelected(d);
    refresh();
  };
  const pending = history.filter((d) => d.status === "pending");

  return (
    <main>
      <header>
        <h1>RiskAware</h1>
        <p>Supplier bank-change triage. All probabilities and costs are assumed values.</p>
        <button
          className="quiet"
          onClick={() => {
            sessionStorage.removeItem("key");
            setKey("");
            setSelected(null);
          }}
        >
          Sign out
        </button>
      </header>
      {error && <p className="error">{error}</p>}

      <section className="tiles">
        {ACTIONS.map((a) => (
          <div key={a}>
            <strong>{history.filter((d) => d.action === a).length}</strong>
            {a}
          </div>
        ))}
        <div>
          <strong>{pending.length}</strong>waiting for review
        </div>
      </section>

      <div className="columns">
        <NewRequest apiKey={key} onDone={done} />
        {selected ? (
          <Result key={selected.id} apiKey={key} decision={selected} onDone={done} />
        ) : (
          <section>
            <h2>Result</h2>
            <p>Submit a request or pick one from the history.</p>
          </section>
        )}
      </div>

      <section>
        <h2>Decision history</h2>
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Supplier</th>
              <th>Amount</th>
              <th>Recommended</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {history.map((d) => (
              <tr key={d.id}>
                <td>{d.id}</td>
                <td>{supplierName(d)}</td>
                <td>{rupees(d.request.amount)}</td>
                <td>
                  <span className={`tag ${d.action}`}>{d.action}</span>
                </td>
                <td>{d.status === "reviewed" ? `reviewed: ${d.review_action}` : d.status}</td>
                <td>
                  <button className="quiet" onClick={() => setSelected(d)}>
                    Open
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}

function NewRequest({ apiKey, onDone }: { apiKey: string; onDone: (d: Decision) => void }) {
  const [mode, setMode] = useState<"clues" | "email">("clues");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const text = (name: string) => String(f.get(name) ?? "");
    const answer = (name: string) => (text(name) === "" ? null : text(name) === "yes");
    const common = { message_id: crypto.randomUUID(), amount: Number(text("amount")) };
    setBusy(true);
    setError("");
    try {
      const body =
        mode === "clues"
          ? {
              ...common,
              supplier: text("supplier"),
              recent_change: f.has("recent_change"),
              clues: Object.fromEntries(Object.keys(CLUE_NAMES).map((c) => [c, answer(c)])),
            }
          : {
              ...common,
              supplier: {
                name: text("supplier"),
                region: text("region"),
                contact_changed_recently: answer("contact_changed"),
                changed_bank_recently: f.has("recent_change"),
              },
              subject: text("subject"),
              body: text("body"),
              authentication_results: text("auth"),
            };
      onDone(await call<Decision>(apiKey, mode === "clues" ? "/decisions" : "/emails", body));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const yesNo = (name: string, label: string) => (
    <label key={name}>
      {label}
      <select name={name} defaultValue="">
        <option value="">not checked</option>
        <option value="yes">yes</option>
        <option value="no">no</option>
      </select>
    </label>
  );

  return (
    <section>
      <h2>New request</h2>
      <p>
        <button className={mode === "clues" ? "" : "quiet"} onClick={() => setMode("clues")}>
          Enter clues
        </button>{" "}
        <button className={mode === "email" ? "" : "quiet"} onClick={() => setMode("email")}>
          Paste email
        </button>
      </p>
      <form onSubmit={submit}>
        <label>
          Supplier
          <input name="supplier" defaultValue="Demo Supplier" required />
        </label>
        <label>
          Amount (₹)
          <input name="amount" type="number" min="1" defaultValue="500000" required />
        </label>
        <label className="inline">
          <input name="recent_change" type="checkbox" /> Supplier changed bank in the last 12 months
        </label>
        {mode === "clues" ? (
          Object.entries(CLUE_NAMES).map(([name, label]) => yesNo(name, label))
        ) : (
          <>
            <p className="note">Synthetic emails only: the text is sent to the Claude API.</p>
            <label>
              Supplier's home region
              <select name="region" defaultValue="west">
                {["north", "south", "east", "west"].map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            {yesNo("contact_changed", CLUE_NAMES.contact_changed)}
            <label>
              Subject
              <input name="subject" defaultValue="Change of bank details" />
            </label>
            <label>
              Email
              <textarea
                name="body"
                rows={6}
                required
                defaultValue="Our bank account has changed. New IFSC: TEST0KOL001. Please pay today."
              />
            </label>
            <label>
              Authentication-Results header
              <input name="auth" defaultValue="spf=pass; dkim=pass" />
            </label>
          </>
        )}
        {error && <p className="error">{error}</p>}
        <button disabled={busy}>{busy ? "Working…" : "Assess"}</button>
      </form>
    </section>
  );
}

function Result(props: { apiKey: string; decision: Decision; onDone: (d: Decision) => void }) {
  const { apiKey, decision: d, onDone } = props;
  const [error, setError] = useState("");
  const clues = Object.entries(d.extraction?.clues ?? d.request.clues ?? {}).filter(
    ([, v]) => v !== null,
  );
  const chart = Object.entries(d.belief).map(([state, p]) => ({
    state,
    percent: Math.round(p * 1000) / 10,
  }));

  async function review(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const button = (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement;
    const f = new FormData(e.currentTarget);
    try {
      onDone(
        await call<Decision>(apiKey, `/decisions/${d.id}/review`, {
          reviewer: String(f.get("reviewer")),
          note: String(f.get("note")),
          action: button.value,
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section>
      <h2>
        Result #{d.id}: <span className={`tag ${d.action}`}>{d.action}</span>
      </h2>

      <h3>Observed evidence</h3>
      <ul>
        {clues.length === 0 && <li>No clues were checked.</li>}
        {clues.map(([name, v]) => (
          <li key={name}>
            {CLUE_NAMES[name] ?? name}: <b>{v ? "yes" : "no"}</b>
          </li>
        ))}
        {d.extraction?.urgency_quote && <li>Quoted from the email: “{d.extraction.urgency_quote}”</li>}
        {d.extraction?.problems.map((p) => (
          <li key={p} className="error">
            {p}
          </li>
        ))}
      </ul>

      <h3>Estimated probabilities</h3>
      <ResponsiveContainer width="100%" height={200}>
        <BarChart data={chart}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="state" />
          <YAxis domain={[0, 100]} unit="%" />
          <Tooltip formatter={(v) => `${v}%`} />
          <Bar dataKey="percent" name="probability" fill="#3b6ea5" isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>

      <h3>Expected cost of each action (assumptions {d.assumptions_version})</h3>
      <table>
        <tbody>
          {ACTIONS.map((a) => (
            <tr key={a} className={a === d.action ? "best" : ""}>
              <td>{a}</td>
              <td>{rupees(d.expected_costs[a])}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {d.status === "pending" && (
        <form onSubmit={review}>
          <h3>Human review</h3>
          <label>
            Your name
            <input name="reviewer" required />
          </label>
          <label>
            Note
            <input name="note" />
          </label>
          {error && <p className="error">{error}</p>}
          <p>
            {ACTIONS.map((a) => (
              <button key={a} value={a}>
                Mark {a}
              </button>
            ))}
          </p>
        </form>
      )}
      {d.status === "reviewed" && (
        <p>
          {d.reviewed_by} decided <b>{d.review_action}</b>.
        </p>
      )}
    </section>
  );
}
