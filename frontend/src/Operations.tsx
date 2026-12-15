import { useEffect, useState, type FormEvent } from "react";

type Party = {
  id: number;
  name: string;
  code: string;
  address: string;
  contact: string;
  terms: number;
  active: boolean;
  balance: string;
};
type Payment = {
  entry_id: number;
  day: string;
  method: string;
  reference: string;
  amount: string;
  reversed: string | null;
};
type Doc = {
  id: number;
  party_id: number;
  number: string;
  reference: string;
  attachment: string;
  entry_id: number;
  day: string;
  due: string;
  subtotal: string;
  discount: string;
  total: string;
  balance: string;
  status: string;
  bucket: string;
  reversed: string;
  payments: Payment[];
  items: {
    description: string;
    quantity: string;
    price: string;
    total: string;
    account_id: number;
  }[];
};
type Report = {
  parties: Party[];
  documents: Doc[];
  total: string;
  control: string;
  difference: string;
  aging: Record<string, string>;
  unlinked: { entry_id: number; memo: string; amount: string }[];
};
type Props = {
  sale: boolean;
  role: string;
  accounts: { id: number; code: string; name: string; kind: string }[];
  request: (path: string, body?: unknown) => Promise<any>;
  refresh: () => Promise<void>;
  money: (s: string) => string;
};

function download(d: Doc, p: Party) {
  const rows = [
    ["Document", d.number, d.status],
    ["Party", p.name, p.address, p.contact],
    ["Issued", d.day, "Due", d.due],
    ["Description", "Quantity", "Unit USD", "Amount USD"],
    ...d.items.map((i) => [i.description, i.quantity, i.price, i.total]),
    ["Subtotal", d.subtotal],
    ["Discount", d.discount],
    ["Total", d.total],
    ["Outstanding", d.balance],
  ];
  const csv = rows
    .map((row) =>
      row
        .map(
          (s) =>
            '"' +
            (/^[=+@-]/.test(s) ? "'" : "") +
            s.replaceAll('"', '""') +
            '"',
        )
        .join(","),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = "document-" + d.id + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export default function Operations({
  sale,
  role,
  accounts,
  request,
  refresh,
  money,
}: Props) {
  const side = sale ? "AR" : "AP",
    who = sale ? "customer" : "vendor",
    what = sale ? "invoice" : "bill",
    write = role !== "read-only";
  const [report, setReport] = useState<Report>(),
    [date, setDate] = useState(new Date().toISOString().slice(0, 10)),
    [search, setSearch] = useState(""),
    [selected, setSelected] = useState(0),
    [filter, setFilter] = useState("All"),
    [mode, setMode] = useState(""),
    [count, setCount] = useState(1),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [revision, reload] = useState(0),
    [active, setActive] = useState("All");
  useEffect(() => {
    let current = true;
    setReport(undefined);
    setError("");
    request("operations/" + side + "?as_of=" + date)
      .then((r) => {
        if (current) setReport(r);
      })
      .catch((e) => {
        if (current) setError(e.message);
      });
    return () => {
      current = false;
    };
  }, [date, revision]);
  async function save(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      await request(path, body);
      setMode("");
      setCount(1);
      setFilter("All");
      reload((n) => n + 1);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const data = Object.fromEntries(form);
    if (mode === who) return save("parties", { ...data, side });
    const { party_id, day, due, number, reference, attachment, discount } =
      data;
    const items = form
      .getAll("description")
      .map((description, i) => ({
        description,
        quantity: form.getAll("quantity")[i],
        price: form.getAll("price")[i],
        account_id: form.getAll("account")[i] ?? null,
      }));
    return save("documents", {
      party_id,
      day,
      due,
      number,
      reference,
      attachment,
      discount,
      items,
    });
  }
  const party = report?.parties.find((p) => p.id === selected);
  const matches = (p: Party) =>
    (p.name + " " + p.code + " " + p.contact)
      .toLowerCase()
      .includes(search.toLowerCase()) &&
    (active === "All" || p.active === (active === "Active"));
  const visible = report?.parties.filter(matches) ?? [];
  const docs =
    report?.documents.filter(
      (d) =>
        (selected
          ? d.party_id === selected
          : visible.some((p) => p.id === d.party_id)) &&
        (filter === "All" ||
          (filter === "Open" ? d.bucket : d.status === filter)),
    ) ?? [];
  function reverse(entry: number, day: string) {
    return (
      write &&
      role !== "legacy" && (
        <form
          className="p-2 my-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (confirm("Post a reversing journal entry?"))
              void save(
                "entries/" + entry + "/reverse",
                Object.fromEntries(new FormData(e.currentTarget)),
              );
          }}
        >
          <input
            aria-label="Reversal date"
            name="day"
            type="date"
            required
            min={day}
            max={date}
            defaultValue={date}
          />
          <button>Reverse #{entry}</button>
        </form>
      )
    );
  }
  return (
    <fieldset disabled={busy} className="min-w-0 space-y-5">
      <div className="flex gap-3 items-center flex-wrap">
        <label>
          As of{" "}
          <input
            type="date"
            value={date}
            onChange={(e) => {
              if (e.target.value) setDate(e.target.value);
            }}
          />
        </label>
        {write &&
          [who, what].map((m) => (
            <button key={m} onClick={() => setMode(mode === m ? "" : m)}>
              {mode === m ? "Cancel" : "+ New " + m}
            </button>
          ))}
      </div>
      {error && (
        <p role="alert" className="text-red-700">
          {error}
        </p>
      )}
      {busy && <p>Saving…</p>}
      {!report && !error && <p>Loading balances…</p>}
      {report && (
        <>
          {mode && (
            <form key={mode} onSubmit={submit}>
              <h2 className="w-full">New {mode}</h2>
              {mode === who ? (
                <>
                  <input name="code" required placeholder="Identifier" />
                  <input name="name" required placeholder="Name" />
                  <input name="contact" placeholder="Contact" />
                  <input name="address" placeholder="Billing address" />
                  <label>
                    Net days{" "}
                    <input
                      name="terms"
                      type="number"
                      min="0"
                      max="365"
                      defaultValue="30"
                      required
                    />
                  </label>
                </>
              ) : (
                <>
                  <select
                    name="party_id"
                    defaultValue={party?.active ? selected : ""}
                    required
                  >
                    <option value="">Choose {who}</option>
                    {report.parties
                      .filter((p) => p.active)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} · Net {p.terms}
                        </option>
                      ))}
                  </select>
                  <input name="number" required placeholder="Document number" />
                  {!sale && (
                    <input
                      name="reference"
                      required
                      placeholder="Vendor invoice reference"
                    />
                  )}
                  <input
                    name="attachment"
                    placeholder="Supporting document ID"
                  />
                  <label>
                    Issued{" "}
                    <input
                      type="date"
                      name="day"
                      max={date}
                      defaultValue={date}
                      required
                    />
                  </label>
                  <label>
                    Due <input type="date" name="due" required />
                  </label>
                  {Array.from({ length: count }, (_, i) => (
                    <div className="flex flex-wrap gap-2 w-full" key={i}>
                      <input
                        required
                        name="description"
                        placeholder="Description"
                      />
                      <label>
                        Qty{" "}
                        <input
                          className="w-24"
                          type="number"
                          name="quantity"
                          required
                          min=".01"
                          step=".01"
                          defaultValue="1"
                        />
                      </label>
                      <label>
                        Unit USD{" "}
                        <input
                          className="w-32"
                          type="number"
                          name="price"
                          required
                          min=".01"
                          step=".01"
                        />
                      </label>
                      {!sale && (
                        <select required name="account">
                          <option value="">Expense or asset</option>
                          {accounts
                            .filter(
                              (a) =>
                                ["Asset", "Expense"].includes(a.kind) &&
                                !["1000", "1100"].includes(a.code),
                            )
                            .map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.code} {a.name}
                              </option>
                            ))}
                        </select>
                      )}
                    </div>
                  ))}
                  <button type="button" onClick={() => setCount(count + 1)}>
                    Add line
                  </button>
                  {count > 1 && (
                    <button type="button" onClick={() => setCount(count - 1)}>
                      Remove last
                    </button>
                  )}
                  {sale && (
                    <label>
                      Discount USD{" "}
                      <input
                        type="number"
                        step=".01"
                        name="discount"
                        min="0"
                        defaultValue="0"
                        required
                      />
                    </label>
                  )}
                </>
              )}
              <button>{mode === who ? "Save " + who : "Save draft"}</button>
            </form>
          )}
          <section>
            <h2>Outstanding · {money(report.total)}</h2>
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
              {Object.entries(report.aging).map(([label, n]) => (
                <div key={label} className="rounded-lg bg-slate-50 p-3">
                  <p className="text-slate-500">
                    {label}
                    {label === "Current" ? "" : " days late"}
                  </p>
                  <strong className="text-lg">{money(n)}</strong>
                </div>
              ))}
            </div>
            <p className="mt-4">
              Ledger {sale ? "1100" : "2000"} · {money(report.control)}
              　Difference · {money(report.difference)}
            </p>
            {report.unlinked.length > 0 && (
              <details>
                <summary>
                  Unlinked journal activity included only in the ledger
                </summary>
                {report.unlinked.map((u, i) => (
                  <p key={i}>
                    #{u.entry_id} {u.memo} · {money(u.amount)}
                  </p>
                ))}
              </details>
            )}
          </section>
          <section className="overflow-auto">
            <h2 className="capitalize">{who}s</h2>
            <input
              placeholder="Search name, code or contact"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setSelected(0);
              }}
            />
            <select
              value={active}
              onChange={(e) => {
                setActive(e.target.value);
                setSelected(0);
              }}
            >
              {["All", "Active", "Inactive"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <table>
              <thead>
                <tr>
                  <th>Profile</th>
                  <th>Code</th>
                  <th>Status</th>
                  <th>Outstanding</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <button
                        className="bg-transparent text-teal-800 hover:bg-teal-50"
                        onClick={() => setSelected(p.id)}
                      >
                        {p.name}
                      </button>
                    </td>
                    <td>{p.code}</td>
                    <td>{p.active ? "Active" : "Inactive"}</td>
                    <td>{money(p.balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section>
            {party && (
              <div className="space-y-2 mb-5">
                <button onClick={() => setSelected(0)}>All {who}s</button>
                <h2>
                  {party.name} statement · {money(party.balance)}
                </h2>
                <p>
                  {party.contact} · {party.address} · Net {party.terms}
                </p>
                {write && (
                  <button
                    onClick={() =>
                      save("parties/" + selected + "/status", {
                        active: !party.active,
                      })
                    }
                  >
                    {party.active ? "Deactivate" : "Reactivate"}
                  </button>
                )}
              </div>
            )}
            <h2 className="capitalize">
              {what}s{" "}
              <select
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                {[
                  "All",
                  "Open",
                  "Draft",
                  "Unpaid",
                  "Partial",
                  "Paid",
                  "Reversed",
                ].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </h2>
            {!docs.length && <p>No matching documents.</p>}
            {docs.map((d) => {
              const p = report.parties.find((p) => p.id === d.party_id)!;
              return (
                <details key={d.id} className="border-t border-slate-200 py-4">
                  <summary className="cursor-pointer">
                    <strong>
                      {d.number} · {p.name}
                    </strong>
                    　Due {d.due}　
                    <span className="text-teal-800">{d.status}</span>　
                    {money(d.balance)} open / {money(d.total)}
                  </summary>
                  <p className="my-3">
                    Issued {d.day} · {d.reference} {d.attachment}{" "}
                    {d.entry_id && "Journal #" + d.entry_id}{" "}
                    {d.reversed && "Reversed " + d.reversed}
                  </p>
                  <div className="overflow-auto">
                    <table>
                      <thead>
                        <tr>
                          <th>Description</th>
                          <th>Qty</th>
                          <th>Price</th>
                          <th>Total</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.items.map((i, k) => (
                          <tr key={k}>
                            <td>
                              {i.description}{" "}
                              {
                                accounts.find((a) => a.id === i.account_id)
                                  ?.name
                              }
                            </td>
                            <td>{i.quantity}</td>
                            <td>{money(i.price)}</td>
                            <td>{money(i.total)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="my-3">
                    Subtotal {money(d.subtotal)} · Discount {money(d.discount)}{" "}
                    · Total {money(d.total)}
                  </p>
                  <button onClick={() => download(d, p)}>Export CSV</button>
                  {write && p.active && !d.entry_id && (
                    <button
                      className="mt-3"
                      onClick={() => save("documents/" + d.id + "/post", {})}
                    >
                      Post {what}
                    </button>
                  )}
                  {d.payments.map((r) => (
                    <div key={r.entry_id} className="my-3">
                      Payment #{r.entry_id} · {r.day} · {r.reference} ·{" "}
                      {r.method} · {money(r.amount)}{" "}
                      {r.reversed
                        ? "Reversed " + r.reversed
                        : reverse(r.entry_id, r.day)}
                    </div>
                  ))}
                  {write && d.bucket && (
                    <form
                      className="mt-4"
                      onSubmit={(e) => {
                        e.preventDefault();
                        void save(
                          "documents/" + d.id + "/payments",
                          Object.fromEntries(new FormData(e.currentTarget)),
                        );
                      }}
                    >
                      <input
                        name="day"
                        type="date"
                        required
                        min={d.day}
                        max={date}
                        defaultValue={date}
                      />
                      <input
                        name="amount"
                        type="number"
                        min=".01"
                        max={d.balance}
                        step=".01"
                        required
                        defaultValue={d.balance}
                      />
                      <input
                        name="reference"
                        required
                        placeholder="Unique payment reference"
                      />
                      <input name="method" required placeholder="Method" />
                      <button>Record payment</button>
                    </form>
                  )}
                  {d.entry_id &&
                    !d.reversed &&
                    !d.payments.some((r) => !r.reversed) &&
                    reverse(d.entry_id, d.day)}
                </details>
              );
            })}
          </section>
        </>
      )}
    </fieldset>
  );
}
