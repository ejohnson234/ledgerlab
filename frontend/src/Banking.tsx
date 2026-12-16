import { useState, useEffect, FormEvent } from "react";
import { Download, Landmark } from "lucide-react";
type Bank = {
  id: number;
  name: string;
  institution: string;
  last4: string;
  balance: string;
  active: boolean;
  cash: number;
  start: string;
  opening: string;
};
type Statement = {
  id: number;
  start: string;
  end: string;
  status: string;
  errors: string[];
  opening: string;
  closing: string;
  source: { filename: string };
};
type Line = {
  id: number;
  day: string;
  memo: string;
  amount: string;
  entry: number;
  reference: string;
  cleared: number | null;
};
type Movement = {
  id: number;
  day: string;
  description: string;
  reference: string;
  external: string;
  amount: string;
  lines: number[];
  adjustment: number | null;
  category: string;
  correction: string;
  suggestions: { line: number; exact: boolean; reason: string }[];
};
type Report = {
  books: Line[];
  movements: Movement[];
  unmatched: number;
  totals: Record<string, string>;
  monthly: Record<string, { deposits: string; withdrawals: string }>;
  reviews: {
    id: number;
    action: string;
    actor: string;
    created: string;
    notes: string;
  }[];
};
type Props = {
  accounts: { id: number; name: string; kind: string; code: string }[];
  role: string;
  request: (path: string, body?: unknown) => Promise<any>;
  refresh: () => Promise<void>;
  money: (value: string) => string;
};
const fields = ["date", "description", "debit", "credit", "reference", "id"];
export default function Banking({
  accounts,
  role,
  request,
  refresh,
  money,
}: Props) {
  const [banks, setBanks] = useState<Bank[]>([]),
    [bank, setBank] = useState<Bank>(),
    [history, setHistory] = useState<Statement[]>([]),
    [s, setStatement] = useState<Statement>(),
    [r, setReport] = useState<Report>();
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(true),
    [query, search] = useState(""),
    [filter, setFilter] = useState("All"),
    [sort, setSort] = useState("Date"),
    [selected, choose] = useState<number>(),
    [notes, note] = useState("");
  const write = role !== "read-only",
    admin = role === "administrator",
    edit =
      write &&
      bank?.active &&
      ["Draft", "In progress"].includes(s?.status || "");
  const path = "reconciliations/" + s?.id;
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
  async function load(id = bank?.id, key?: number) {
    const list: Bank[] = await request("banks");
    const current = list.find((b) => b.id === id) || list[0];
    const statements: Statement[] = current
      ? await request("banks/" + current.id + "/statements")
      : [];
    const statement =
      statements.find((t) => t.id === key) ||
      statements.find((t) => !["Rejected", "Voided"].includes(t.status)) ||
      statements[0];
    const report =
      statement && !["Rejected", "Voided"].includes(statement.status)
        ? await request("reconciliations/" + statement.id)
        : undefined;
    setBanks(list);
    setBank(current);
    setHistory(statements);
    setStatement(statement);
    setReport(report);
    choose(undefined);
    note("");
  }
  useEffect(() => {
    void run(() => load());
  }, []);
  function act(
    action: string,
    values = {},
    message = action + " this reconciliation?",
  ) {
    if (!window.confirm(message)) return;
    void run(async () => {
      await request(path, { action, notes, ...values });
      await load(bank?.id, s?.id);
      await refresh();
    });
  }
  function submit(e: FormEvent<HTMLFormElement>, upload = false) {
    e.preventDefault();
    const form = e.currentTarget,
      data = Object.fromEntries(new FormData(form));
    void run(async () => {
      if (upload) {
        const file = data.file as File;
        if (file.size > 1000000) throw Error("Choose a CSV up to 1 MB.");
        const content = new TextDecoder("utf-8", {
          fatal: true,
          ignoreBOM: true,
        }).decode(await file.arrayBuffer());
        const mapping = Object.fromEntries(
          fields.filter((k) => data[k]).map((k) => [k, data[k]]),
        );
        const { start, end, opening, closing } = data;
        const result = await request("banks/" + bank?.id + "/statements", {
          start,
          end,
          opening,
          closing,
          filename: file.name,
          content,
          mapping,
        });
        await load(bank?.id, result.id);
      } else {
        const result = await request("banks", data);
        await load(result.id);
      }
      form.reset();
      await refresh();
    });
  }
  const movement = r?.movements.find((m) => m.id === selected);
  const rows = r?.movements
    .filter(
      (m) =>
        (filter === "All" ||
          (filter === "Unmatched") === (!m.lines.length && !m.correction)) &&
        [m.description, m.reference, m.external, m.day]
          .join(" ")
          .toLowerCase()
          .includes(query.toLowerCase()),
    )
    .sort((a, b) =>
      sort === "Amount"
        ? Number(b.amount) - Number(a.amount)
        : sort === "Description"
          ? a.description.localeCompare(b.description)
          : a.day.localeCompare(b.day),
    );
  function accountOptions(kind: string) {
    return accounts
      .filter(
        (a) =>
          a.kind === kind &&
          a.code !== "1100" &&
          (kind !== "Asset" || !banks.some((b) => b.cash === a.id)),
      )
      .map((a) => (
        <option key={a.id} value={a.id}>
          {a.code} · {a.name}
        </option>
      ));
  }
  return (
    <fieldset disabled={busy} className="space-y-5 banking">
      {busy && <p role="status">Loading banking records…</p>}
      {error && (
        <p
          role="alert"
          className="sticky top-2 z-10 bg-red-50 text-red-800 p-4"
        >
          {error}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {banks.map((b) => (
          <button
            key={b.id}
            aria-pressed={b.id === bank?.id}
            className="flex-col items-start p-5 bg-white text-slate-700 border border-slate-200 hover:bg-teal-50 aria-pressed:bg-[#12394a] aria-pressed:text-white"
            onClick={() => run(() => load(b.id))}
          >
            <span className="flex gap-2">
              <Landmark size={18} />
              {b.name} {b.active ? "" : "· Inactive"}
            </span>
            <strong className="text-2xl">{money(b.balance)}</strong>
            {b.institution} · •••• {b.last4} · USD
          </button>
        ))}
      </div>
      {write && (
        <details open={!banks.length}>
          <summary>Add bank account</summary>
          <form onSubmit={submit}>
            <label>
              Account name
              <input name="name" required />
            </label>
            <label>
              Institution
              <input name="institution" required />
            </label>
            <label>
              Last four digits
              <input name="last4" required pattern="[0-9]{4}" maxLength={4} />
            </label>
            <label>
              Dedicated cash account
              <select name="cash" required>
                <option value="">Select asset</option>
                {accountOptions("Asset")}
              </select>
            </label>
            <label>
              Opening date
              <input name="start" type="date" required />
            </label>
            <label>
              Opening USD
              <input name="opening" defaultValue="0.00" required />
            </label>
            <button>Add account</button>
          </form>
        </details>
      )}
      {bank && (
        <div className="flex items-center gap-3 flex-wrap">
          <span>
            GL {accounts.find((a) => a.id === bank.cash)?.code} · Opened{" "}
            {bank.start} at {money(bank.opening)}
          </span>
          {admin && (
            <button
              onClick={() =>
                confirm("Change bank status?") &&
                run(async () => {
                  await request(
                    "banks/" + bank.id + "/status?active=" + !bank.active,
                    {},
                  );
                  await load();
                })
              }
            >
              {bank.active ? "Deactivate" : "Activate"}
            </button>
          )}
        </div>
      )}
      {write && bank?.active && (
        <details key={bank.id}>
          <summary>Import statement</summary>
          <form onSubmit={(e) => submit(e, true)}>
            <label>
              CSV · UTF-8, up to 1 MB
              <input type="file" name="file" accept=".csv" required />
            </label>
            {["start", "end", "opening", "closing"].map((k, i) => (
              <label key={k}>
                {["Start date", "End date", "Opening USD", "Closing USD"][i]}
                <input type={i < 2 ? "date" : "text"} name={k} required />
              </label>
            ))}
            <p className="w-full">
              Map headers below or use the defaults. Use YYYY-MM-DD and unsigned
              debits for withdrawals, credits for deposits. Reference and ID are
              optional.
            </p>
            {fields.map((k) => (
              <label key={k}>
                {k}
                <input className="w-32" name={k} placeholder={k} />
              </label>
            ))}
            <button>Validate & import</button>
          </form>
        </details>
      )}
      {s && (
        <section>
          <label>
            Statement history
            <select
              value={s.id}
              onChange={(e) => run(() => load(bank?.id, +e.target.value))}
            >
              {history.map((t) => (
                <option value={t.id} key={t.id}>
                  #{t.id} · {t.start} – {t.end} · {t.status} ·{" "}
                  {t.source.filename}
                </option>
              ))}
            </select>
          </label>
          <p className="mt-3">
            Opening {money(s.opening)} · Closing {money(s.closing)}
          </p>
          {s.errors.length > 0 && (
            <div role="alert" className="max-h-48 overflow-auto text-red-700">
              {s.errors.map((e, i) => (
                <p key={i}>{e}</p>
              ))}
            </div>
          )}
        </section>
      )}
      {r && s && (
        <>
          <section>
            <div className="flex justify-between flex-wrap">
              <h2>Reconciliation · {s.status}</h2>
              <button
                onClick={() =>
                  run(async () => {
                    const a = document.createElement("a");
                    a.href = URL.createObjectURL(
                      await request(path + "?csv=true"),
                    );
                    a.download = "reconciliation-" + s.id + ".csv";
                    a.click();
                    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                  })
                }
              >
                <Download size={16} />
                Export CSV
              </button>
            </div>
            <div className="grid md:grid-cols-3 gap-5 mt-4">
              {[
                [
                  "statement",
                  "transit",
                  "outstanding",
                  "corrections",
                  "adjusted_bank",
                ],
                ["base_books", "adjustments", "adjusted_books"],
                ["opening_gap", "difference"],
              ].map((group) => (
                <div className="p-4 bg-slate-50 rounded-xl" key={group[0]}>
                  {group.map((k, i) => (
                    <p
                      key={k}
                      className={
                        "flex justify-between py-1 capitalize " +
                        (i === group.length - 1
                          ? "font-bold border-t border-slate-200"
                          : "")
                      }
                    >
                      <span>
                        {k === "outstanding"
                          ? "Less outstanding"
                          : k.replaceAll("_", " ")}
                      </span>
                      {money(r.totals[k])}
                    </p>
                  ))}
                </div>
              ))}
            </div>
          </section>
          <section className="overflow-auto">
            <h2>Bank transactions · {r.unmatched} unmatched</h2>
            <div className="flex gap-2 flex-wrap mb-4">
              <input
                aria-label="Search transactions"
                placeholder="Search description or ID"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
              <select
                aria-label="Filter"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option>All</option>
                <option>Unmatched</option>
                <option>Resolved</option>
              </select>
              <select
                aria-label="Sort by"
                value={sort}
                onChange={(e) => setSort(e.target.value)}
              >
                <option>Date</option>
                <option>Amount</option>
                <option>Description</option>
              </select>
            </div>
            <table aria-label="Bank transactions">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Description</th>
                  <th>USD</th>
                  <th>Resolution</th>
                </tr>
              </thead>
              <tbody>
                {rows?.map((m) => (
                  <tr key={m.id}>
                    <td>{m.day}</td>
                    <td>
                      {m.description}
                      <small className="block">
                        #{m.id} · {m.reference} {m.external}
                      </small>
                    </td>
                    <td>{money(m.amount)}</td>
                    <td>
                      {m.lines.length || m.correction ? (
                        <>
                          {m.correction || m.category || "Matched"}{" "}
                          {m.lines.join(", ")}
                          {edit &&
                            !m.adjustment &&
                            (!m.correction || admin) && (
                              <button
                                className="ml-auto"
                                onClick={() => {
                                  const reason = prompt(
                                    "Reason for cancellation",
                                  );
                                  if (reason)
                                    act(
                                      "cancel",
                                      { movement: m.id, notes: reason },
                                      "Cancel resolution?",
                                    );
                                }}
                              >
                                Cancel
                              </button>
                            )}
                        </>
                      ) : (
                        <button
                          className="ml-auto"
                          onClick={() => choose(m.id)}
                        >
                          {m.suggestions[0]?.exact
                            ? "Exact candidate"
                            : m.suggestions.length
                              ? "Suggested"
                              : "Unmatched"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {movement && (
              <div
                key={movement.id}
                className="mt-4 border-t border-slate-200 py-4"
              >
                <h2>
                  {movement.description} · {money(movement.amount)}
                </h2>
                {movement.suggestions.map((o) => (
                  <p key={o.line}>
                    Line {o.line} · {o.reason}
                  </p>
                ))}
                {edit && (
                  <>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        act(
                          "match",
                          {
                            movement: movement.id,
                            lines: new FormData(e.currentTarget)
                              .getAll("line")
                              .map(Number),
                          },
                          "Confirm selected lines?",
                        );
                      }}
                    >
                      <label className="w-full">
                        Select one or more cash lines totaling{" "}
                        {money(movement.amount)}
                        <select
                          multiple
                          required
                          name="line"
                          className="w-full"
                        >
                          {r.books
                            .filter(
                              (l) =>
                                !l.cleared &&
                                l.amount.startsWith("-") ===
                                  movement.amount.startsWith("-"),
                            )
                            .map((l) => (
                              <option value={l.id} key={l.id}>
                                #{l.id} · {l.day} · {money(l.amount)} · {l.memo}{" "}
                                {l.reference}
                              </option>
                            ))}
                        </select>
                      </label>
                      <button>Confirm match</button>
                    </form>
                    <details>
                      <summary>Record unbooked activity</summary>
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          act(
                            "adjust",
                            {
                              movement: movement.id,
                              ...Object.fromEntries(
                                new FormData(e.currentTarget),
                              ),
                            },
                            "Post " +
                              money(movement.amount) +
                              " to cash and the selected offset account?",
                          );
                        }}
                      >
                        <label>
                          Type
                          <select name="category">
                            <option>
                              {movement.amount.startsWith("-")
                                ? "Fee"
                                : "Interest"}
                            </option>
                            <option>Other</option>
                          </select>
                        </label>
                        <label>
                          Offset account
                          <select required name="account">
                            <option value="">Select account</option>
                            {accountOptions(
                              movement.amount.startsWith("-")
                                ? "Expense"
                                : "Revenue",
                            )}
                          </select>
                        </label>
                        <button>Post adjustment</button>
                      </form>
                    </details>
                    {admin && (
                      <button
                        onClick={() => {
                          const reason = prompt("Evidence of bank error");
                          if (reason)
                            act(
                              "correct",
                              { movement: movement.id, notes: reason },
                              "Verify bank error and exclude from adjusted balance?",
                            );
                        }}
                      >
                        Verify bank error
                      </button>
                    )}
                  </>
                )}
              </div>
            )}
          </section>
          <section className="overflow-auto">
            <h2>Cash ledger through {s.end}</h2>
            <table aria-label="Cash ledger">
              <thead>
                <tr>
                  <th>Line</th>
                  <th>Date</th>
                  <th>Journal</th>
                  <th>USD</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {r.books.map((l) => (
                  <tr key={l.id}>
                    <td>{l.id}</td>
                    <td>{l.day}</td>
                    <td>
                      #{l.entry} · {l.memo} {l.reference}
                    </td>
                    <td>{money(l.amount)}</td>
                    <td>
                      {l.cleared
                        ? "Cleared #" + l.cleared
                        : l.amount.startsWith("-")
                          ? "Outstanding"
                          : "In transit"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section>
            <h2>Statement cash movement</h2>
            {Object.entries(r.monthly).map(([month, v]) => (
              <p key={month}>
                {month} · Deposits {money(v.deposits)} · Withdrawals{" "}
                {money(v.withdrawals)}
              </p>
            ))}
            <p>
              Bank charges {money(r.totals.fees)} · Interest{" "}
              {money(r.totals.interest)}
            </p>
          </section>
          <section>
            <h2>Review history</h2>
            {r.reviews.map((a) => (
              <p key={a.id}>
                {new Date(a.created).toLocaleString()} · {a.actor} · {a.action}{" "}
                {a.notes}
              </p>
            ))}
            {write &&
              bank?.active &&
              history.find(
                (t) => !["Rejected", "Voided"].includes(t.status),
              ) === s && (
                <div className="flex flex-wrap gap-3 mt-4">
                  <label>
                    Review notes
                    <input
                      value={notes}
                      onChange={(e) => note(e.target.value)}
                    />
                  </label>
                  {(edit
                    ? [
                        ...(s.status === "Draft" ? ["start"] : []),
                        "complete",
                        "void",
                      ]
                    : admin
                      ? [
                          ...(s.status === "Completed" ? ["approve"] : []),
                          "reopen",
                        ]
                      : []
                  ).map((a) => (
                    <button
                      className="capitalize"
                      key={a}
                      onClick={() => act(a)}
                    >
                      {a}
                    </button>
                  ))}
                </div>
              )}
          </section>
        </>
      )}
    </fieldset>
  );
}
