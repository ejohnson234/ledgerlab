import { useEffect, useState, FormEvent, ReactNode } from "react";
type Account = { id: number; name: string; code: string; kind: string };
type Line = { account_id: number; debit?: string; credit?: string };
type Entry = {
  id: number;
  day: string;
  lines: Line[];
  memo: string;
  posted: boolean;
};
type Plan = {
  id: number;
  description: string;
  reference: string;
  kind: string;
  amount: string;
  start: string;
  end: string;
  active: boolean;
  next: string;
  recognized: string;
  remaining: string;
  method: string;
  life: number;
  residual: string;
  category: string;
  acquisition: number;
  acquisition_entry: number;
  acquisition_day: string;
  expense: number;
  liability: number;
  asset: number;
  contra: number;
  frequency: number;
  lines: Line[];
  schedule: {
    day: string;
    amount: string;
    entry: number;
    action: string;
    status: string;
  }[];
};
type Task = {
  name: string;
  username: string;
  completed: string;
  evidence: string;
  actor: string;
};
type Close = {
  id: number;
  start: string;
  end: string;
  annual: boolean;
  status: string;
  tasks: Task[];
  preparer: string;
};
type Trial = {
  debit: string;
  credit: string;
  rows: { code: string; name: string; debit: string; credit: string }[];
};
type Flow = {
  start: string;
  end: string;
  summary: Record<string, string>;
  breakdown: Record<string, string>;
  alerts: string[];
  rows: {
    entry: number;
    day: string;
    memo: string;
    category: string;
    amount: string;
  }[];
  noncash: { entry: number; memo: string; amounts: Record<string, string> }[];
};
type Review = {
  close: Close;
  history: {
    actor: string;
    action: string;
    notes: string;
    created: string;
    entry: number;
  }[];
  report: {
    blocks: string[];
    exceptions: string[];
    trial: Trial;
    post_trial?: Trial;
    statements: { earnings: string };
    preview: Line[];
    opening_equity: string;
    equity_activity?: string;
    transfer: string;
    ending_equity: string;
  };
};
type Props = {
  accounts: Account[];
  entries: Entry[];
  me: { role: string; actor: string };
  request: (path: string, body?: unknown) => Promise<any>;
  refresh: () => Promise<void>;
  money: (v: string) => string;
};
const year = new Date().getFullYear();
function grid(title: string, cols: string[], rows: ReactNode[][]) {
  return (
    <div className="overflow-auto">
      <table aria-label={title}>
        <thead>
          <tr>
            {cols.map((c, i) => (
              <th key={i}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((v, j) => (
                <td key={j}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p className="py-3 text-slate-500">No records</p>}
    </div>
  );
}
function download(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function csv(name: string, rows: (string | number)[][]) {
  download(
    new Blob(
      [
        rows
          .map((row) =>
            row
              .map((v) => '"' + String(v).replaceAll('"', '""') + '"')
              .join(","),
          )
          .join("\r\n"),
      ],
      { type: "text/csv" },
    ),
    name,
  );
}
export default function Finance({
  accounts,
  entries,
  me,
  request,
  refresh,
  money,
}: Props) {
  const [tab, setTab] = useState("Close"),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(""),
    [q, query] = useState(""),
    [start, from] = useState(year + "-01-01"),
    [end, to] = useState(year + "-12-31"),
    [compare, setCompare] = useState(""),
    [until, setUntil] = useState("");
  const [plans, setPlans] = useState<Plan[]>([]),
    [closes, setCloses] = useState<Close[]>([]),
    [review, setReview] = useState<Review>(),
    [people, setPeople] = useState<{ id: number; name: string }[]>([]),
    [flows, setFlows] = useState<Flow[]>([]),
    [selected, select] = useState<number>(),
    [annual, setAnnual] = useState(false),
    [count, setCount] = useState(2);
  const [sources, setSources] = useState<
      { id: number; entry: number; memo: string; day: string; amount: string }[]
    >([]),
    [roles, setRoles] = useState<{
      roles: Record<string, string>;
      current: Record<number, string>;
    }>({ roles: {}, current: {} }),
    [controls, setControls] = useState<
      {
        account: number;
        register: string;
        ledger: string;
        difference: string;
      }[]
    >([]);
  const admin = me.role === "administrator",
    write = me.role !== "read-only",
    canClose = write && me.role !== "legacy";
  const params =
    "cash-flow?start=" +
    start +
    "&end=" +
    end +
    (compare && until
      ? "&compare_start=" + compare + "&compare_end=" + until
      : "");
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function load(key = review?.close.id) {
    const [p, s, cl, rc, cf, m] = await Promise.all(
      [
        "plans",
        "acquisitions",
        "close",
        "register-control?end=" + end,
        params,
        "classifications",
      ].map((x) => request(x)),
    );
    const id = key || cl.closes[0]?.id;
    setReview(id ? await request("close/" + id) : undefined);
    setCloses(cl.closes);
    setPeople(cl.people);
    setPlans(p);
    setSources(s);
    setControls(rc);
    setFlows(cf);
    setRoles(m);
  }
  useEffect(() => {
    void run(() => load());
  }, []);
  function change(path: string, body: object, message: string) {
    if (!confirm(message)) return;
    void run(async () => {
      const result = await request(path, body);
      await refresh();
      await load(path === "close" ? result.id : review?.close.id);
    });
  }
  function form(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    return Object.fromEntries(new FormData(e.currentTarget)) as Record<
      string,
      string
    >;
  }
  function acct(name: string, label: string, kind?: string) {
    return (
      <label>
        {label}
        <select required name={name}>
          <option value="">Select account</option>
          {accounts
            .filter((a) => !kind || a.kind === kind)
            .map((a) => (
              <option value={a.id} key={a.id}>
                {a.code} · {a.name}
              </option>
            ))}
        </select>
      </label>
    );
  }
  function amt(name: string, label: string) {
    return (
      <label>
        {label}
        <input required name={name} type="number" step=".01" min="0" />
      </label>
    );
  }
  function day(name: string, label: string) {
    return (
      <label>
        {label}
        <input required type="date" name={name} />
      </label>
    );
  }
  function lines(ls: Line[]) {
    return grid(
      "Journal detail",
      ["Account", "Debit", "Credit"],
      ls.map((l) => [
        accounts.find((a) => a.id === l.account_id)?.name,
        money(l.debit || "0"),
        money(l.credit || "0"),
      ]),
    );
  }
  function drill(id: number) {
    return id ? (
      <button className="journal-link" onClick={() => select(id)}>
        #{id}
      </button>
    ) : null;
  }
  const entry = entries.find((e) => e.id === selected);
  const matches = (s: string) => s.toLowerCase().includes(q.toLowerCase());
  const r = review?.report,
    c = review?.close;
  const trial = (t: Trial, title: string) => (
    <details>
      <summary>
        {title} · {money(t.debit)} / {money(t.credit)}
      </summary>
      {grid(
        title,
        ["Account", "Debit", "Credit"],
        t.rows.map((row) => [
          row.code + " · " + row.name,
          money(row.debit),
          money(row.credit),
        ]),
      )}
      <button
        onClick={() =>
          csv("trial", [
            ["Code", "Name", "Debit", "Credit"],
            ...t.rows.map((x) => [x.code, "'" + x.name, x.debit, x.credit]),
          ])
        }
      >
        Export trial CSV
      </button>
    </details>
  );
  function action(action: string, task?: number) {
    const notes = prompt(
      action === "complete"
        ? "Evidence or supporting reference"
        : "Review notes, exceptions or reason",
    );
    if (notes !== null)
      change(
        "close/" + c?.id,
        { action, task, notes },
        action + " · " + c?.end + "?",
      );
  }
  const filtered = plans.filter(
    (p) =>
      p.kind === tab &&
      matches(p.reference + " " + p.description) &&
      p.start <= end &&
      p.end >= start,
  );
  return (
    <fieldset disabled={busy} className="banking finance space-y-5">
      <div className="flex gap-2 flex-wrap">
        {[
          "Close",
          "Recurring",
          "Accrual",
          "Prepaid",
          "Asset",
          "Cash flows",
        ].map((t) => (
          <button
            key={t}
            aria-pressed={t === tab}
            className="bg-slate-200 text-slate-800 aria-pressed:bg-teal-800 aria-pressed:text-white hover:bg-slate-300"
            onClick={() => {
              setTab(t);
              query("");
              setError("");
            }}
          >
            {t === "Asset" ? "Fixed assets" : t}
          </button>
        ))}
      </div>
      {busy && <p role="status">Updating ledger reports…</p>}
      {error && (
        <p
          role="alert"
          className="sticky top-2 p-4 text-red-800 bg-red-50 z-10"
        >
          {error}
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void run(() => load());
        }}
      >
        <label>
          Search
          <input
            type="search"
            value={q}
            onChange={(e) => query(e.target.value)}
          />
        </label>
        <label>
          From
          <input
            type="date"
            required
            value={start}
            onChange={(e) => from(e.target.value)}
          />
        </label>
        <label>
          Through
          <input
            type="date"
            required
            value={end}
            onChange={(e) => to(e.target.value)}
          />
        </label>
        {tab === "Cash flows" && (
          <>
            <label>
              Compare from
              <input
                type="date"
                required={!!until}
                value={compare}
                onChange={(e) => setCompare(e.target.value)}
              />
            </label>
            <label>
              Compare through
              <input
                type="date"
                required={!!compare}
                value={until}
                onChange={(e) => setUntil(e.target.value)}
              />
            </label>
          </>
        )}
        <button>Refresh reports</button>
      </form>
      {entry && (
        <div
          role="dialog"
          aria-label="Journal detail"
          className="fixed inset-0 z-20 bg-slate-900/50 flex items-center justify-center p-5"
        >
          <section className="w-full max-w-xl overflow-auto max-h-full">
            <button className="float-right" onClick={() => select(undefined)}>
              Dismiss
            </button>
            <h2>
              #{entry.id} · {entry.memo}
            </h2>
            <p>
              {entry.day} · {entry.posted ? "Posted" : "Draft"}
            </p>
            {lines(entry.lines)}
          </section>
        </div>
      )}
      {tab === "Close" ? (
        <>
          {canClose && (
            <details>
              <summary>Start a close</summary>
              <form
                onSubmit={(e) => {
                  const { start, retained, task, assignee } = form(e);
                  change(
                    "close",
                    {
                      start,
                      annual,
                      retained: retained || null,
                      tasks: task
                        ? task.split(",").map((name) => ({ name, assignee }))
                        : [],
                    },
                    "Create this checklist?",
                  );
                }}
              >
                {day("start", "First day of month")}
                <label>
                  Period
                  <select
                    value={annual ? "year" : "month"}
                    onChange={(e) => setAnnual(e.target.value === "year")}
                  >
                    <option value="month">Monthly</option>
                    <option value="year">Fiscal year</option>
                  </select>
                </label>
                {annual && acct("retained", "Retained earnings", "Equity")}
                <label>
                  Extra tasks, comma separated
                  <input name="task" />
                </label>
                <label>
                  Assignee
                  <select name="assignee">
                    {people.map((p) => (
                      <option value={p.id} key={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button>Create close</button>
              </form>
            </details>
          )}
          {!closes.length ? (
            <section>No close checklists yet.</section>
          ) : (
            <section>
              <label>
                Close history
                <select
                  value={c?.id}
                  onChange={(e) => run(() => load(+e.target.value))}
                >
                  {closes
                    .filter(
                      (x) =>
                        x.id === c?.id ||
                        (matches(x.status + " " + x.end) &&
                          x.end >= start &&
                          x.start <= end),
                    )
                    .map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.start} – {x.end} ·{" "}
                        {x.annual ? "Fiscal year" : "Month"} · {x.status}
                      </option>
                    ))}
                </select>
              </label>
            </section>
          )}
          {r && c && (
            <>
              <section>
                <h2>
                  {c.status} · {c.tasks.filter((t) => t.completed).length} of{" "}
                  {c.tasks.length} complete
                </h2>
                <progress
                  className="w-full accent-teal-700"
                  max={c.tasks.length}
                  value={c.tasks.filter((t) => t.completed).length}
                />
                {c.tasks.map((t, i) => (
                  <div
                    className="flex justify-between items-center py-3 border-b border-slate-100"
                    key={i}
                  >
                    <div>
                      {t.name} · {t.username || "Team"}
                      <p className="text-slate-500">
                        {t.actor} {t.completed} {t.evidence}
                      </p>
                    </div>
                    {canClose &&
                      ["Draft", "In progress"].includes(c.status) &&
                      (!t.username ||
                        me.actor.endsWith(" · " + t.username)) && (
                        <button onClick={() => action("complete", i)}>
                          Record evidence
                        </button>
                      )}
                  </div>
                ))}
                {r.blocks.map((b) => (
                  <p key={b} className="text-red-700">
                    Blocking · {b}
                  </p>
                ))}
                {r.exceptions.map((b) => (
                  <p key={b} className="text-amber-800">
                    Document exception · {b}
                  </p>
                ))}
                <p className="my-4">
                  Net income {money(r.statements.earnings)}
                </p>
                {trial(r.trial, "Adjusted trial balance")}
                {c.annual && (
                  <>
                    <h2>Equity rollforward</h2>
                    <p>
                      {r.equity_activity === undefined ? (
                        <>Before transfer {money(r.opening_equity)}</>
                      ) : (
                        <>
                          Opening {money(r.opening_equity)} · Direct activity{" "}
                          {money(r.equity_activity)}
                        </>
                      )}{" "}
                      · Transfer {money(r.transfer)} · Ending{" "}
                      {money(r.ending_equity)}
                    </p>
                    {lines(r.preview)}
                  </>
                )}
                {r.post_trial &&
                  trial(r.post_trial, "Post-close trial balance")}
                <div className="flex gap-3 mt-4">
                  {canClose && ["Draft", "In progress"].includes(c.status) && (
                    <button
                      disabled={!!r.blocks.length}
                      onClick={() => action("submit")}
                    >
                      Submit for review
                    </button>
                  )}
                  {admin &&
                    c.status === "Pending review" &&
                    c.preparer !== me.actor && (
                      <>
                        <button onClick={() => action("approve")}>
                          {c.annual ? "Approve and post" : "Approve close"}
                        </button>
                        <button onClick={() => action("reject")}>Reject</button>
                      </>
                    )}
                  {admin && c.status === "Closed" && (
                    <button onClick={() => action("reopen")}>Reopen</button>
                  )}
                </div>
              </section>
              <section>
                <h2>Review history</h2>
                {review.history.map((h, i) => (
                  <p key={i}>
                    {h.created} · {h.actor} · {h.action} · {h.notes}{" "}
                    {drill(h.entry)}
                  </p>
                ))}
              </section>
            </>
          )}
        </>
      ) : tab === "Cash flows" ? (
        <>
          <section>
            <h2>Indirect statement of cash flows</h2>
            <button
              onClick={() =>
                run(async () =>
                  download(await request(params + "&export=true"), "cash-flow"),
                )
              }
            >
              Export CSV
            </button>
            {flows.length > 0 &&
              grid(
                "Cash flow summary",
                ["Measure", ...flows.map((f) => f.start + " – " + f.end)],
                Object.keys(flows[0].summary).map((k) => [
                  k,
                  ...flows.map((f) => money(f.summary[k])),
                ]),
              )}
            {flows.length > 0 &&
              grid(
                "Indirect bridge",
                ["Component", ...flows.map((f) => f.end)],
                Object.keys(flows[0].breakdown).map((k) => [
                  k,
                  ...flows.map((f) => money(f.breakdown[k])),
                ]),
              )}
          </section>
          {flows.map((f, i) => (
            <section key={i}>
              <h2>
                {f.start} – {f.end}
              </h2>
              {f.alerts.map((a, i) => (
                <p key={i} className="text-red-700">
                  {a}
                </p>
              ))}
              {grid(
                "Transactions",
                ["Date", "Journal", "Memo", "Activity", "USD"],
                f.rows
                  .filter((x) => matches(x.memo + x.category))
                  .map((x) => [
                    x.day,
                    drill(x.entry),
                    x.memo,
                    x.category,
                    money(x.amount),
                  ]),
              )}
              <h2>Noncash investing and financing</h2>
              {f.noncash.map((x) => (
                <p key={x.entry}>
                  {drill(x.entry)} {x.memo} ·{" "}
                  {Object.entries(x.amounts)
                    .map(([k, v]) => k + " " + money(v))
                    .join(" · ")}
                </p>
              ))}
            </section>
          ))}
          <details>
            <summary>Account classifications</summary>
            {admin && (
              <form
                onSubmit={(e) => {
                  const d = form(e);
                  change(
                    "classifications/" +
                      d.account +
                      "?role=" +
                      encodeURIComponent(d.role),
                    {},
                    "Save permanent account classification?",
                  );
                }}
              >
                {acct("account", "Unmapped account")}
                <label>
                  Classification
                  <select name="role">
                    {Object.keys(roles.roles).map((k) => (
                      <option key={k}>{k}</option>
                    ))}
                  </select>
                </label>
                <button>Assign</button>
              </form>
            )}
            {grid(
              "Mappings",
              ["Account", "Classification"],
              accounts.map((a) => [
                a.name,
                roles.current[a.id] ||
                  (["Revenue", "Expense"].includes(a.kind)
                    ? "Net income"
                    : "Unmapped"),
              ]),
            )}
          </details>
        </>
      ) : (
        <>
          {write && (
            <details key={tab}>
              <summary>Add {tab.toLowerCase()}</summary>
              <form
                onSubmit={(e) => {
                  const d = form(e);
                  const body: Record<string, unknown> = { kind: tab, ...d };
                  if (d.frequency) body.frequency = +d.frequency;
                  if (tab === "Accrual") body.reverse = !!d.reverse;
                  if (tab === "Recurring") {
                    const lines = [];
                    for (let i = 0; i < count; i++) {
                      lines.push({
                        account_id: d["gl" + i],
                        [d["side" + i]]: d["value" + i],
                      });
                      for (const k of ["gl", "side", "value"])
                        delete body[k + i];
                    }
                    body.lines = lines;
                  }
                  change(
                    "plans",
                    body,
                    "Save schedule and preview occurrences?",
                  );
                }}
              >
                <label>
                  Unique reference
                  <input name="reference" required />
                </label>
                <label>
                  Description
                  <input name="description" required />
                </label>
                {day("start", tab === "Asset" ? "In service" : "Start date")}
                {["Recurring", "Prepaid"].includes(tab) && (
                  <>
                    {day("end", "End date")}
                    <label>
                      Frequency
                      <select name="frequency">
                        <option value="1">Monthly</option>
                        <option value="3">Quarterly</option>
                        <option value="12">Annual</option>
                      </select>
                    </label>
                  </>
                )}
                {tab === "Recurring" ? (
                  <>
                    {Array.from({ length: count }, (_, i) => (
                      <div key={i} className="flex gap-3 flex-wrap w-full">
                        {acct("gl" + i, "Line " + (i + 1))}
                        <label>
                          Side
                          <select
                            name={"side" + i}
                            defaultValue={i ? "credit" : "debit"}
                          >
                            <option>debit</option>
                            <option>credit</option>
                          </select>
                        </label>
                        {amt("value" + i, "Amount")}
                      </div>
                    ))}
                    <button type="button" onClick={() => setCount(count + 1)}>
                      Add line
                    </button>
                  </>
                ) : (
                  acct("expense", "Expense", "Expense")
                )}
                {tab === "Accrual" && (
                  <>
                    {amt("amount", "Amount")}
                    {acct("liability", "Accrued liability", "Liability")}
                    <label>
                      Reverse next month
                      <input type="checkbox" name="reverse" />
                    </label>
                  </>
                )}
                {["Asset", "Prepaid"].includes(tab) && (
                  <label>
                    Posted acquisition
                    <select required name="acquisition">
                      <option value="">Choose debit line</option>
                      {sources.map((s) => (
                        <option key={s.id} value={s.id}>
                          #{s.entry} · {s.day} · {s.memo} · {money(s.amount)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {tab === "Asset" && (
                  <>
                    <label>
                      Category
                      <input required name="category" />
                    </label>
                    {acct("contra", "Accumulated depreciation", "Asset")}
                    {amt("residual", "Residual")}
                    <label>
                      Life in months
                      <input name="life" type="number" min="1" required />
                    </label>
                    <label>
                      Method
                      <select name="method">
                        <option>Straight</option>
                        <option>Declining</option>
                      </select>
                    </label>
                  </>
                )}
                <button>Save schedule</button>
              </form>
            </details>
          )}
          {!filtered.length && <section>No matching schedules</section>}
          {filtered.map((p) => (
            <section key={p.id}>
              <h2>
                {p.reference} · {p.description}
              </h2>
              <p>
                {p.start} – {p.end} ·{" "}
                {p.active ? "Active" : tab === "Asset" ? "Disposed" : "Paused"}{" "}
                · Next {p.next || "—"}
              </p>
              {tab === "Asset" && (
                <p>
                  {p.category} · {p.method} · {p.life} months · Residual{" "}
                  {money(p.residual)}
                </p>
              )}
              <p className="my-3">
                {p.acquisition_entry && (
                  <>
                    Acquired {p.acquisition_day} · {drill(p.acquisition_entry)}{" "}
                    ·{" "}
                  </>
                )}
                Amount {money(p.amount)} · Recognized {money(p.recognized)}{" "}
                {["Asset", "Prepaid"].includes(tab) &&
                  " · Remaining " + money(p.remaining)}
              </p>
              <div className="flex gap-2 flex-wrap mb-3">
                {write && p.active && p.next && (
                  <button
                    onClick={() =>
                      change(
                        "plans/" + p.id + "/process?through=" + end,
                        {},
                        "Generate drafts through " + end + "?",
                      )
                    }
                  >
                    Generate through {end}
                  </button>
                )}
                {write && tab === "Recurring" && (
                  <button
                    onClick={() =>
                      change(
                        "plans/" + p.id + "/toggle",
                        {},
                        "Change template status?",
                      )
                    }
                  >
                    {p.active ? "Pause" : "Resume"}
                  </button>
                )}
                <button
                  onClick={() =>
                    csv("schedule", [
                      ["Date", "Action", "Amount", "Journal", "Status"],
                      ...p.schedule.map((x) => [
                        x.day,
                        x.action,
                        x.amount,
                        x.entry || "",
                        x.status,
                      ]),
                    ])
                  }
                >
                  Export CSV
                </button>
              </div>
              <details>
                <summary>Schedule and journals</summary>
                {p.kind === "Recurring" ? (
                  lines(p.lines)
                ) : (
                  <p>
                    {[p.asset, p.contra, p.expense, p.liability]
                      .filter(Boolean)
                      .map((k) => accounts.find((a) => a.id === k)?.name)
                      .join(" · ")}
                  </p>
                )}
                {grid(
                  "Schedule",
                  ["Date", "Action", "USD", "Journal", "Status"],
                  p.schedule.map((x) => [
                    x.day,
                    x.action,
                    money(x.amount),
                    drill(x.entry),
                    x.status === "Draft" &&
                    write &&
                    (admin || tab !== "Accrual") ? (
                      <button
                        onClick={() =>
                          change(
                            "generated/" + x.entry + "/post",
                            {},
                            "Approve and post journal " + x.entry + "?",
                          )
                        }
                      >
                        Approve & post
                      </button>
                    ) : (
                      x.status
                    ),
                  ]),
                )}
              </details>
              {admin && tab === "Asset" && p.active && (
                <details>
                  <summary>Dispose or retire</summary>
                  <form
                    onSubmit={(e) =>
                      change(
                        "plans/" + p.id + "/dispose",
                        form(e),
                        "Post disposal and retire asset?",
                      )
                    }
                  >
                    {day("day", "Disposal date")}
                    {amt("proceeds", "Proceeds")}
                    {acct("cash", "Cash", "Asset")}
                    {acct("gain", "Gain", "Revenue")}
                    {acct("loss", "Loss", "Expense")}
                    <button>Post disposal</button>
                  </form>
                </details>
              )}
            </section>
          ))}
          {["Asset", "Prepaid"].includes(tab) && (
            <section>
              <h2>Register controls through {end}</h2>
              {grid(
                "Register controls",
                ["Account", "Register", "Ledger", "Difference"],
                controls.map((x) => [
                  accounts.find((a) => a.id === x.account)?.name,
                  money(x.register),
                  money(x.ledger),
                  money(x.difference),
                ]),
              )}
            </section>
          )}
        </>
      )}
    </fieldset>
  );
}
