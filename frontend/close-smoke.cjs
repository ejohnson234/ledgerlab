const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
    headless: true,
  });
  try {
    let p = await browser.newPage();
    p.setDefaultTimeout(15000);
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    const {
      DEMO_ORG: org,
      DEMO_USER: user,
      DEMO_REVIEW_PASSWORD: password,
    } = process.env;
    assert(org && user && password, "Set demo credentials");
    await p.goto("http://localhost:" + (process.env.UI_PORT || 5173));
    for (let [name, val] of Object.entries({
      org,
      username: user,
      password: password,
    }))
      await p.locator("[name=" + name + "]").fill(val);
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).click();
    await click("Open ledger");
    await click("Financial close");
    for (let [name, t] of [
      ["Close", "Equity rollforward"],
      ["Recurring", "Hosting"],
      ["Accrual", "Payroll Nov"],
      ["Prepaid", "Annual insurance"],
      ["Fixed assets", "Studio 2"],
      ["Cash flows", "$4,760.05"],
    ]) {
      await click(name);
      await p.getByText(t).first().waitFor();
      console.log(name, "OK");
    }
    await p.locator(".journal-link").first().click();
    await p.getByRole("dialog").waitFor();
    await click("Dismiss");
    let event = p.waitForEvent("download");
    await click("Export CSV");
    assert.equal((await event).suggestedFilename(), "cash-flow.csv");
    assert.deepEqual(errors, []);
    console.log("Drill-down and export OK");
  } finally {
    await browser.close();
  }
})();
