// Run with the seed helper and a local LedgerLab instance. See README.md.
const fs = require("node:fs"),
  path = require("node:path"),
  assert = require("node:assert/strict");
const { chromium } = require(
  require.resolve("playwright-core", {
    paths: [path.resolve(__dirname, "../frontend")],
  }),
);
const demo = JSON.parse(fs.readFileSync(0, "utf8"));
const out = path.join(__dirname, "screenshots");
fs.mkdirSync(out, { recursive: true });
async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 1140 },
      locale: "en-US",
      timezoneId: "UTC",
    });
    page.setDefaultTimeout(7000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const button = (name) =>
      page.getByRole("button", { name, exact: true }).click();
    const wait = (t) =>
      page.getByText(t).filter({ visible: true }).first().waitFor();
    const login = async (org) => {
      await page.goto(
        "http://localhost:" + Number(process.env.UI_PORT || 5173),
      );
      for (const [key, val] of Object.entries({
        org,
        username: demo.user,
        password: demo.password,
      }))
        await page.locator('[name="' + key + '"]').fill(String(val));
      await button("Open ledger");
      await wait("Recent entries");
      await wait("Alder Design Studio");
    };
    const shot = async (name, ready) => {
      await wait(ready);
      await page.evaluate(async () => {
        await document.fonts.ready;
        window.scrollTo(0, 0);
      });
      await page.mouse.move(0, 0);
      assert.deepEqual(errors, []);
      assert.equal(
        await page
          .locator("input[type=password], [role=alert], fieldset[disabled]")
          .count(),
        0,
      );
      assert(!(await page.locator("body").innerText()).includes(demo.password));
      await page.screenshot({
        path: path.join(out, name + ".png"),
        animations: "disabled",
        caret: "hide",
      });
      console.log(name);
    };
    await login(demo.bank);
    const card = page.getByText("Debit balances").locator("..");
    assert(
      await card.evaluate(
        (el) =>
          getComputedStyle(el).backgroundColor !== getComputedStyle(el).color,
      ),
      "Debit balance must be legible",
    );
    await page.locator("summary").filter({ hasText: "Check 104" }).click();
    await page.locator("summary").filter({ hasText: "Monthly Fee" }).click();
    await shot("dashboard", "$20,302.00");
    await button("Chart of accounts");
    await shot("chart-of-accounts", "Bank charges");
    await button("Journal");
    await page.locator("summary").filter({ hasText: "Check 104" }).click();
    await shot("journal-entry", "Dr $50.00");
    await button("General ledger");
    await button("Run report");
    await shot("general-ledger", "Download CSV");
    await button("Trial balance");
    await shot("trial-balance", "Total");
    for (const [tab, doc] of [
      ["Receivables", "INV-001"],
      ["Payables", "AP-002"],
    ]) {
      await button(tab);
      await page.getByLabel("As of").fill(demo.year + "-12-31");
      await page.locator("summary").filter({ hasText: doc }).click();
      await shot(tab.toLowerCase(), "Issued");
    }
    await button("Banking");
    await shot("bank-reconciliation", "Reconciliation · Completed");
    await button("Sign out");
    await login(demo.close);
    await button("Income statement");
    await button("Run report");
    await shot("financial-statements", "Net income");
    await button("Financial close");
    await shot("financial-close", "Equity rollforward");
    for (const [tab, file] of [
      ["Recurring", "recurring-journals"],
      ["Prepaid", "prepaid-expenses"],
    ]) {
      await button(tab);
      await page.getByText("Schedule and journals", { exact: true }).click();
      await shot(file, "Posted");
    }
    await button("Fixed assets");
    await shot("fixed-assets", "Studio 3");
    await page.getByRole("searchbox").fill("Studio 2");
    await page.getByText("Schedule and journals", { exact: true }).click();
    await shot("depreciation", "Depreciate");
    await button("Cash flows");
    await shot("cash-flow", "$4,760.05");
    await button("Sign out");
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
