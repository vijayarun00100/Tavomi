const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { button, exploreDemo, openListedWorkspace, sampleName } = require("./browser-entry.cjs");

const preview = new URL(process.argv[2] || "http://127.0.0.1:8765");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(preview.hostname), "Use a local server.");

async function checkHistory(browser) {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const path = () => new URL(page.url()).pathname;
  const heading = name => page.getByRole("heading", { name, exact: true }).waitFor();
  const picker = () => page.getByTestId("workspace-picker").waitFor();
  const dialog = page.getByRole("dialog");

  try {
    await page.goto(preview.href);
    await exploreDemo(page);
    assert.equal(path(), "/workspaces");
    await page.goBack();
    await page.getByTestId("welcome-screen").waitFor();
    assert.equal(path(), "/");
    await page.goForward();
    await picker();
    await openListedWorkspace(page, sampleName);
    const workspace = path().replace(/\/overview$/, "");
    assert.match(workspace, /^\/workspaces\/[\w-]+$/);

    await button(page, "Documents").click();
    await heading("Documents");
    assert.equal(path(), workspace + "/documents");
    await button(page, "Transactions").click();
    await heading("Transactions");
    assert.equal(path(), workspace + "/transactions");
    await page.goBack();
    await heading("Documents");
    await page.goForward();
    await heading("Transactions");
    assert.equal((await page.reload()).status(), 200);
    await heading("Transactions");

    const payment = button(page, "View Malligai Jewellers, ₹2,000, 5 Jul 2026");
    await payment.click();
    await dialog.getByText("TVM-G0705", { exact: true }).waitFor();
    const paymentPath = path();
    assert.ok(paymentPath.startsWith(workspace + "/transactions/transaction/"));
    await page.goBack();
    await dialog.waitFor({ state: "hidden" });
    assert.equal(path(), workspace + "/transactions");
    await page.goForward();
    await dialog.getByText("TVM-G0705", { exact: true }).waitFor();
    await dialog.getByRole("button", { name: /^Open Family current account\.csv Sheet 1/ }).click();
    const source = dialog.getByText(/Source location · Sheet 1 · row 6/);
    await source.waitFor();
    const documentPath = path();
    assert.ok(documentPath.startsWith(workspace + "/transactions/document/"));
    await page.goBack();
    await dialog.getByText("TVM-G0705", { exact: true }).waitFor();
    await page.goForward();
    await source.waitFor();
    await page.goBack();
    await dialog.getByText("TVM-G0705", { exact: true }).waitFor();
    await button(dialog, "Close dialog").click();
    await dialog.waitFor({ state: "hidden" });
    assert.equal(path(), workspace + "/transactions");
    assert.equal((await page.goto(new URL(documentPath, preview).href)).status(), 200);
    await dialog.getByRole("heading", { name: "Family current account.csv", exact: true }).waitFor();
    await button(dialog, "Close dialog").click();
    await dialog.waitFor({ state: "hidden" });
    assert.equal(path(), workspace + "/transactions");

    await button(page, "Overview").click();
    await button(page, "Ask about Needs a receipt").click();
    await page.getByText(/2026-07-05 · Malligai Jewellers · ₹2,000/).waitFor();
    const chatPath = path();
    assert.ok(chatPath.startsWith(workspace + "/chats/chat-"));
    await button(page, "All chats").click();
    await button(page, "Open chat Which payment needs a receipt?").waitFor();
    await page.goBack();
    await button(page, "All chats").waitFor();
    assert.equal(path(), chatPath);
    assert.equal((await page.reload()).status(), 200);
    await page.getByText(/2026-07-05 · Malligai Jewellers · ₹2,000/).waitFor();
    await button(page, "New chat").click();
    assert.equal(path(), workspace + "/chats/new");
    await page.goBack();
    await page.getByText(/2026-07-05 · Malligai Jewellers · ₹2,000/).waitFor();

    await button(page, "Switch workspace").click();
    await picker();
    await page.getByRole("textbox", { name: "Workspace name" }).fill("Fictional routing test");
    await button(page, "Create workspace").click();
    await button(page, "Start voice input").waitFor();
    assert.notEqual(path(), workspace + "/overview");
    const otherWorkspace = path();
    await page.goBack();
    await picker();
    await page.goBack();
    await page.getByText(/2026-07-05 · Malligai Jewellers · ₹2,000/).waitFor();
    assert.equal(path(), chatPath);
    await page.goForward();
    await picker();
    await page.goForward();
    await button(page, "Start voice input").waitFor();
    assert.equal(path(), otherWorkspace);

    await button(page, "More").click();
    await button(dialog, "Leave demo").click();
    await page.getByTestId("welcome-screen").waitFor();
    await page.goBack();
    await page.getByTestId("welcome-screen").waitFor();
    assert.equal(path(), "/");

    // A different guest account cannot restore a case URL from browser history.
    await exploreDemo(page);
    const rejected = page.waitForResponse(response => new URL(response.url()).pathname === "/api/cases/select");
    assert.equal((await page.goto(new URL(paymentPath, preview).href)).status(), 200);
    assert.equal((await rejected).status(), 404);
    await picker();
    assert.equal(path(), "/workspaces");
    assert.equal(await dialog.count(), 0);
    assert.deepEqual(errors, []);
  } finally {
    await page.context().close();
  }
}

async function run() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_EXECUTABLE,
  });
  try {
    await checkHistory(browser);
    console.log("PASS browser history, deep reloads, evidence, saved chats, workspace switching and case isolation.");
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
