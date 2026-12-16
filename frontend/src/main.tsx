import Finance from "./Finance";
import { ClipboardCheck } from "lucide-react";
import Banking from "./Banking";
import { Landmark } from "lucide-react";
import Operations from "./Operations";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  LayoutDashboard,
  ListTree,
  Scale,
  LogOut,
  Layers,
  Plus,
} from "lucide-react";
import "./style.css";
type Account = { id: number; code: string; name: string; kind: string };
type Amount = { debit: string; credit: string };
type Entry = {
  id: number;
  day: string;
  memo: string;
  posted: boolean;
  reversal_of: number | null;
  lines: (Amount & { account_id: number })[];
};
type Data = {
  me: { actor: string; role: string };
  periods: {
    id: number;
    start_date: string;
    end_date: string;
    closed: boolean;
  }[];
  audit: {
    id: number;
    subject_id: number;
    action: string;
    actor: string;
    created: string;
  }[];

  accounts: Account[];
  entries: Entry[];
  balance: Amount & {
    organization: string;
    rows: (Omit<Account, "id"> & Amount)[];
  };
};
const pages = [
  "Dashboard",
  "Chart of accounts",
  "Journal",
  "Trial balance",
  "General ledger",
  "Income statement",
  "Balance sheet",
  "Periods",
  "Audit history",
  "Receivables",
  "Payables",
  "Banking",
  "Financial close",
];
const icons = [
  LayoutDashboard,
  ListTree,
  BookOpen,
  Scale,
  BookOpen,
  LayoutDashboard,
  Scale,
  Layers,
  ListTree,
  BookOpen,
  BookOpen,
  Landmark,
  ClipboardCheck,
];
function money(value: string) {
  const [whole, cents = "00"] = value.split(".");
  return (
    "$" +
    whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") +
    "." +
    cents.padEnd(2, "0")
  );
}
function App() {
  const [key, setKey] = useState(""),
    [data, setData] = useState<Data>(),
    [page, setPage] = useState(0),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [count, setCount] = useState(2);
  const [legacy, setLegacy] = useState(false);
  async function request(path: string, body?: unknown, token = key) {
    const result = await fetch("/api/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    if (result.ok && result.headers.get("Content-Type")?.includes("text/csv"))
      return result.blob();
    const json = await result.json();
    if (!result.ok)
      throw Error(
        typeof json.detail === "string"
          ? json.detail
          : "Check the fields and use amounts with up to two decimal places.",
      );
    return json;
  }
  async function refresh(
    path?: string,
    body?: unknown,
    form?: HTMLFormElement,
    credentials?: FormData,
  ) {
    setBusy(true);
    setError("");
    try {
      let token = key;
      if (credentials && !legacy) {
        token = (await request("login", Object.fromEntries(credentials), ""))
          .token;
        setKey(token);
      }
      if (path) {
        await request(path, body);
        form?.reset();
        setCount(2);
      }
      const [accounts, entries, balance, me, periods, audit] =
        await Promise.all(
          [
            "accounts",
            "entries",
            "trial-balance",
            "me",
            "periods",
            "audit",
          ].map((p) => request(p, undefined, token)),
        );
      setData({ accounts, entries, balance, me, periods, audit });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function navigate(i: number) {
    setPage(i);
    setError("");
    setCount(2);
  }
  const brand = (
    <div className="flex items-center gap-3 text-xl font-bold">
      <Layers className="text-teal-400" />
      LedgerLab
    </div>
  );
  const alert = error && (
    <p role="alert" className="my-4 text-red-700">
      {error}
    </p>
  );
  if (!data)
    return (
      <main className="min-h-screen grid place-items-center">
        <form
          className="w-88 max-w-full grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            refresh(
              undefined,
              undefined,
              undefined,
              new FormData(e.currentTarget),
            );
          }}
        >
          {brand}
          {legacy ? (
            <label>
              Organization access key
              <input
                className="mt-2 w-full"
                required
                type="password"
                value={key}
                onChange={(e) => setKey(e.target.value)}
              />
            </label>
          ) : (
            <>
              <label>
                Organization ID
                <input
                  className="w-full"
                  name="org"
                  required
                  type="number"
                  min="1"
                />
              </label>
              <label>
                Username
                <input
                  className="w-full"
                  name="username"
                  autoComplete="username"
                  required
                />
              </label>
              <label>
                Password
                <input
                  className="w-full"
                  name="password"
                  autoComplete="current-password"
                  type="password"
                  required
                />
              </label>
            </>
          )}
          <button
            type="button"
            disabled={busy}
            className="bg-slate-600"
            onClick={() => {
              setLegacy(!legacy);
              setKey("");
              setError("");
            }}
          >
            {legacy ? "Use individual sign-in" : "Use organization key"}
          </button>
          <button disabled={busy}>Open ledger</button>
          {alert}
        </form>
      </main>
    );
  const { accounts, entries, balance, me, periods, audit } = data;
  const write = me.role !== "read-only",
    admin = me.role === "administrator";
  const reversed = new Set(entries.map((e) => e.reversal_of));
  return (
    <div className="md:flex min-h-screen">
      <aside className="bg-[#102938] text-white p-6 md:w-60 shrink-0">
        {brand}
        <nav className="flex md:flex-col gap-2 my-8 overflow-auto">
          {pages.map((label, i) => {
            const Icon = icons[i];
            return (
              <button
                key={label}
                aria-current={page === i}
                onClick={() => navigate(i)}
              >
                <Icon size={17} />
                {label}
              </button>
            );
          })}
        </nav>
        <button
          disabled={busy}
          onClick={() => {
            if (me.role !== "legacy")
              void request("logout", {}).catch(() =>
                setError(
                  "Session revocation failed. Sign in again to continue.",
                ),
              );
            setKey("");
            setData(undefined);
            navigate(0);
          }}
        >
          <LogOut size={16} />
          Sign out
        </button>
      </aside>
      <main className="p-5 md:p-10 min-w-0 flex-1 max-w-7xl mx-auto">
        <header className="flex justify-between items-center mb-8 flex-wrap gap-3">
          <div>
            <p className="text-slate-500">
              {balance.organization} · USD · {me.actor} ({me.role})
            </p>
            <h1 className="text-3xl font-semibold mt-1">{pages[page]}</h1>
          </div>
          {write && page === 0 && (
            <button onClick={() => navigate(2)}>
              <Plus size={18} />
              New entry
            </button>
          )}
        </header>
        {alert}
        {page === 0 && (
          <div className="grid lg:grid-cols-3 gap-4 mb-8">
            {[
              ["Debit balances", money(balance.debit)],
              ["Credit balances", money(balance.credit)],
              ["Draft entries", entries.filter((e) => !e.posted).length],
            ].map(([name, value]) => (
              <section
                key={name}
                className="first:bg-teal-800! first:text-white"
              >
                <p>{name}</p>
                <strong className="block text-2xl mt-3">{value}</strong>
              </section>
            ))}
          </div>
        )}
        {write && page === 1 && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              refresh(
                "accounts",
                Object.fromEntries(new FormData(e.currentTarget)),
                e.currentTarget,
              );
            }}
          >
            <input
              name="code"
              placeholder="Account code"
              required
              pattern="[0-9]{3,10}"
            />
            <input name="name" placeholder="Account name" required />
            <select name="kind">
              {["Asset", "Liability", "Equity", "Revenue", "Expense"].map(
                (k) => (
                  <option key={k}>{k}</option>
                ),
              )}
            </select>
            <button disabled={busy}>Add account</button>
          </form>
        )}
        {write && page === 2 && (
          <form
            className="grid"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              refresh(
                "entries",
                {
                  day: f.get("day"),
                  memo: f.get("memo"),
                  lines: Array.from({ length: count }, (_, i) => ({
                    account_id: Number(f.get("account" + i)),
                    debit: f.get("debit" + i) || "0",
                    credit: f.get("credit" + i) || "0",
                  })),
                },
                e.currentTarget,
              );
            }}
          >
            <h2>New journal entry</h2>
            <input name="day" type="date" required />
            <input name="memo" placeholder="Description" required />
            {Array.from({ length: count }, (_, i) => (
              <div key={i} className="grid grid-cols-[2fr_1fr_1fr] gap-2">
                <select name={"account" + i} required>
                  <option value="">Account</option>
                  {accounts.map((a) => (
                    <option value={a.id} key={a.id}>
                      {a.code} · {a.name}
                    </option>
                  ))}
                </select>
                {["debit", "credit"].map((k) => (
                  <input
                    key={k}
                    name={k + i}
                    inputMode="decimal"
                    placeholder={k}
                  />
                ))}
              </div>
            ))}
            <div className="flex gap-2 flex-wrap">
              <button type="button" onClick={() => setCount(count + 1)}>
                + Line
              </button>
              {count > 2 && (
                <button type="button" onClick={() => setCount(count - 1)}>
                  Remove last
                </button>
              )}
              <button disabled={busy}>Save draft</button>
            </div>
          </form>
        )}
        {page === 0 || page === 2 ? (
          <section>
            <h2>{page === 0 ? "Recent entries" : "Journal entries"}</h2>
            {entries.length === 0 && <p>No entries yet</p>}
            {entries.slice(0, page === 0 ? 6 : undefined).map((e) => (
              <div
                key={e.id}
                className="flex items-start gap-4 border-t border-slate-100 py-4"
              >
                <details className="flex-1">
                  <summary className="cursor-pointer font-medium">
                    {e.memo}
                    <div className="text-slate-500 text-xs mt-1">
                      #{e.id} · {e.day}
                    </div>
                  </summary>
                  {e.lines.map((l, i) => (
                    <p key={i} className="mt-2">
                      {accounts.find((a) => a.id === l.account_id)?.name} ·{" "}
                      {Number(l.debit)
                        ? "Dr " + money(l.debit)
                        : "Cr " + money(l.credit)}
                    </p>
                  ))}
                  {e.reversal_of && <p>Reverses #{e.reversal_of}</p>}
                  {reversed.has(e.id) ? (
                    <p>Reversed</p>
                  ) : (
                    e.posted &&
                    !e.reversal_of &&
                    write &&
                    me.role !== "legacy" && (
                      <form
                        className="mt-3"
                        onSubmit={(event) => {
                          event.preventDefault();
                          if (
                            confirm(
                              "Post a permanent reversal of #" + e.id + "?",
                            )
                          )
                            refresh("entries/" + e.id + "/reverse", {
                              day: new FormData(event.currentTarget).get("day"),
                            });
                        }}
                      >
                        <label>
                          Reversal date{" "}
                          <input required type="date" name="day" min={e.day} />
                        </label>
                        <button disabled={busy}>Post reversal</button>
                      </form>
                    )
                  )}
                </details>
                {e.posted ? (
                  <span className="bg-teal-50 text-teal-800 rounded-full px-3 py-1">
                    Posted
                  </span>
                ) : write ? (
                  <button
                    disabled={busy}
                    onClick={() => refresh("entries/" + e.id + "/post", {})}
                  >
                    Post draft
                  </button>
                ) : (
                  <span>Draft</span>
                )}
              </div>
            ))}
          </section>
        ) : page === 1 ? (
          <section className="overflow-auto">
            <h2>Accounts</h2>
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Type</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((a) => (
                  <tr key={a.id}>
                    <td>{a.code}</td>
                    <td>{a.name}</td>
                    <td>{a.kind}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ) : page === 7 ? (
          <>
            {admin && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  refresh(
                    "periods",
                    Object.fromEntries(new FormData(e.currentTarget)),
                    e.currentTarget,
                  );
                }}
              >
                <label>
                  From <input type="date" required name="start_date" />
                </label>
                <label>
                  Through <input type="date" required name="end_date" />
                </label>
                <button disabled={busy}>Create open period</button>
              </form>
            )}
            <section>
              {periods.map((p) => (
                <div
                  className="flex flex-wrap items-center justify-between border-b py-3"
                  key={p.id}
                >
                  #{p.id} · {p.start_date} – {p.end_date} ·{" "}
                  {p.closed ? "Closed" : "Open"}
                  {admin && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        refresh("periods/" + p.id, { closed: !p.closed })
                      }
                    >
                      {p.closed ? "Reopen" : "Close"}
                    </button>
                  )}
                </div>
              ))}
            </section>
          </>
        ) : page === 8 ? (
          <section>
            {!audit.length && "No changes recorded yet"}
            {audit.map((a) => (
              <p className="border-b py-3" key={a.id}>
                {new Date(a.created).toLocaleString()} · {a.actor} · {a.action}{" "}
                #{a.subject_id}
              </p>
            ))}
          </section>
        ) : page === 12 ? (
          <Finance {...{ accounts, entries, me, request, refresh, money }} />
        ) : page === 11 ? (
          <Banking
            accounts={accounts}
            role={me.role}
            request={request}
            refresh={refresh}
            money={money}
          />
        ) : page >= 9 ? (
          <Operations
            key={page}
            sale={page === 9}
            role={me.role}
            accounts={accounts}
            request={request}
            refresh={refresh}
            money={money}
          />
        ) : (
          <Report
            key={page}
            page={page}
            accounts={accounts}
            request={request}
            initial={balance}
          />
        )}
      </main>
    </div>
  );
}
type Statement = {
  income: StatementRow[];
  sheet: StatementRow[];
  totals: Record<string, string>;
  prior: string;
  closed_earnings: string;
  earnings: string;
  equity: string;
  liabilities_and_equity: string;
};
type StatementRow = {
  code: string;
  name: string;
  kind: string;
  amount: string;
};
type Ledger = {
  opening: string;
  closing: string;
  rows: (Amount & {
    day: string;
    entry: number;
    memo: string;
    balance: string;
  })[];
};
function Report({
  page,
  accounts,
  initial,
  request,
}: {
  page: number;
  accounts: Account[];
  initial: Data["balance"];
  request: (path: string) => Promise<any>;
}) {
  const [trial, setTrial] = useState<Data["balance"] | undefined>(
    page === 3 ? initial : undefined,
  );
  const [ledger, setLedger] = useState<Ledger>();
  const [statements, setStatements] = useState<Statement[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const year = new Date().getFullYear();
  const [start, setStart] = useState(page >= 5 ? year + "-01-01" : "");
  const [end, setEnd] = useState(page >= 5 ? year + "-12-31" : "");
  const [account, setAccount] = useState(String(accounts[0]?.id ?? ""));
  const [compare, setCompare] = useState(false);
  function clear() {
    setTrial(undefined);
    setLedger(undefined);
    setStatements([]);
    setError("");
  }
  async function run(download = false) {
    setBusy(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (start) params.set("start", start);
      if (end) params.set("end", end);
      if (page === 3) setTrial(await request("trial-balance?" + params));
      else if (page === 4) {
        params.set("account_id", account);
        if (download) {
          const url = URL.createObjectURL(
            await request("ledger?" + params + "&download=true"),
          );
          const link = document.createElement("a");
          link.href = url;
          link.download = "ledger.csv";
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } else setLedger(await request("ledger?" + params));
      } else {
        const queries = [params.toString()];
        if (compare) {
          const previous = (date: string) => {
            const d = new Date(date + "T00:00:00Z");
            const month = d.getUTCMonth();
            d.setUTCFullYear(d.getUTCFullYear() - 1);
            if (d.getUTCMonth() !== month) d.setUTCDate(0);
            return d.toISOString().slice(0, 10);
          };
          queries.push("start=" + previous(start) + "&end=" + previous(end));
        }
        setStatements(
          await Promise.all(queries.map((q) => request("statements?" + q))),
        );
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <form
        onChange={clear}
        onSubmit={(e) => {
          e.preventDefault();
          run();
        }}
      >
        <fieldset disabled={busy} className="flex flex-wrap items-end gap-3">
          {page === 4 && (
            <label>
              Account
              <select
                className="block"
                required
                value={account}
                onChange={(e) => setAccount(e.target.value)}
              >
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.code} · {a.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            {page === 6 ? "Earnings from" : "From"}
            <input
              className="block"
              required={page >= 5}
              type="date"
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </label>
          <label>
            {page === 6 ? "As of" : "Through"}
            <input
              className="block"
              required={page >= 5}
              type="date"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
            />
          </label>
          {page >= 5 && (
            <label>
              <input
                type="checkbox"
                checked={compare}
                onChange={(e) => setCompare(e.target.checked)}
              />{" "}
              Compare prior year
            </label>
          )}
          <button>{busy ? "Loading…" : "Run report"}</button>
          {ledger && (
            <button type="button" onClick={() => run(true)}>
              Download CSV
            </button>
          )}
        </fieldset>
      </form>
      {error && (
        <p role="alert" className="text-red-700">
          {error}
        </p>
      )}
      {trial && (
        <section className="overflow-auto">
          <h2>
            Posted balances · {start || "Beginning"} – {end || "Latest"}
          </h2>
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
                <th>Type</th>
                <th>Debit</th>
                <th>Credit</th>
              </tr>
            </thead>
            <tbody>
              {trial.rows.map((a) => (
                <tr key={a.code}>
                  <td>{a.code}</td>
                  <td>{a.name}</td>
                  <td>{a.kind}</td>
                  <td>{money(a.debit)}</td>
                  <td>{money(a.credit)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={3}>Total</td>
                <td>{money(trial.debit)}</td>
                <td>{money(trial.credit)}</td>
              </tr>
            </tfoot>
          </table>
        </section>
      )}
      {ledger && (
        <section className="overflow-auto">
          <h2>
            Opening {money(ledger.opening)} · Closing {money(ledger.closing)}
          </h2>
          <p>Credit balances appear as negative amounts.</p>
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Journal</th>
                <th>Description</th>
                <th>Debit</th>
                <th>Credit</th>
                <th>Balance</th>
              </tr>
            </thead>
            <tbody>
              {ledger.rows.map((r, i) => (
                <tr key={i}>
                  <td>{r.day}</td>
                  <td>#{r.entry}</td>
                  <td>{r.memo}</td>
                  <td>{money(r.debit)}</td>
                  <td>{money(r.credit)}</td>
                  <td>{money(r.balance)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {statements.map((s, i) => {
        const totals =
          page === 5
            ? [
                ["Revenue", s.totals.Revenue],
                ["Expenses", s.totals.Expense],
                ["Net income", s.earnings],
              ]
            : [
                ["Assets", s.totals.Asset],
                ["Liabilities", s.totals.Liability],
                ["Equity accounts", s.totals.Equity],
                ["Prior earnings", s.prior],
                ["Current earnings", s.earnings],
                ["Less earnings already closed", s.closed_earnings],
                ["Total equity", s.equity],
                ["Liabilities and equity", s.liabilities_and_equity],
              ];
        return (
          <section key={i} className="overflow-auto mb-5">
            <h2>{i ? "Prior year" : "Selected period"}</h2>
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Account</th>
                  <th>Type</th>
                  <th>Amount</th>
                </tr>
              </thead>
              <tbody>
                {(page === 5 ? s.income : s.sheet).map((r) => (
                  <tr key={r.code}>
                    <td>{r.code}</td>
                    <td>{r.name}</td>
                    <td>{r.kind}</td>
                    <td>{money(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                {totals.map(([name, value]) => (
                  <tr key={name}>
                    <td colSpan={3}>{name}</td>
                    <td className="text-right">{money(value)}</td>
                  </tr>
                ))}
              </tfoot>
            </table>
          </section>
        );
      })}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
