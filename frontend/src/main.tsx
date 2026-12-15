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
  lines: (Amount & { account_id: number })[];
};
type Data = {
  accounts: Account[];
  entries: Entry[];
  balance: Amount & {
    organization: string;
    rows: (Omit<Account, "id"> & Amount)[];
  };
};
const pages = ["Dashboard", "Chart of accounts", "Journal", "Trial balance"];
const icons = [LayoutDashboard, ListTree, BookOpen, Scale];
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
  async function request(path: string, body?: unknown) {
    const result = await fetch("/api/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + key,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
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
  ) {
    setBusy(true);
    setError("");
    try {
      if (path) {
        await request(path, body);
        form?.reset();
        setCount(2);
      }
      const [accounts, entries, balance] = await Promise.all(
        ["accounts", "entries", "trial-balance"].map((p) => request(p)),
      );
      setData({ accounts, entries, balance });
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
            refresh();
          }}
        >
          {brand}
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
          <button disabled={busy}>Open ledger</button>
          {alert}
        </form>
      </main>
    );
  const { accounts, entries, balance } = data;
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
            <p className="text-slate-500">{balance.organization} · USD</p>
            <h1 className="text-3xl font-semibold mt-1">{pages[page]}</h1>
          </div>
          {page === 0 && (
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
                className="first:bg-teal-800 first:text-white"
              >
                <p>{name}</p>
                <strong className="block text-2xl mt-3">{value}</strong>
              </section>
            ))}
          </div>
        )}
        {page === 1 && (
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
        {page === 2 && (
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
                </details>
                {e.posted ? (
                  <span className="bg-teal-50 text-teal-800 rounded-full px-3 py-1">
                    Posted
                  </span>
                ) : (
                  <button
                    disabled={busy}
                    onClick={() => refresh("entries/" + e.id + "/post", {})}
                  >
                    Post draft
                  </button>
                )}
              </div>
            ))}
          </section>
        ) : (
          <section className="overflow-auto">
            <h2>{page === 3 ? "Posted balances · All dates" : "Accounts"}</h2>
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Type</th>
                  {page === 3 && (
                    <>
                      <th>Debit</th>
                      <th>Credit</th>
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {balance.rows.map((a) => (
                  <tr key={a.code}>
                    <td>{a.code}</td>
                    <td>{a.name}</td>
                    <td>{a.kind}</td>
                    {page === 3 && (
                      <>
                        <td>{money(a.debit)}</td>
                        <td>{money(a.credit)}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
              {page === 3 && (
                <tfoot>
                  <tr>
                    <td colSpan={3}>Total</td>
                    <td>{money(balance.debit)}</td>
                    <td>{money(balance.credit)}</td>
                  </tr>
                </tfoot>
              )}
            </table>
          </section>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
