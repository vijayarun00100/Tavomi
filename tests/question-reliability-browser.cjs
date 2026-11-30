const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");
const { button, exploreDemo, openListedWorkspace, sampleName } = require("./browser-entry.cjs");

const url = new URL(process.argv[2] || "http://127.0.0.1:8765");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), "Use a local server.");
const question = "Did this account receive any dividends?";
const screenshots = process.env.TAVOMI_QUESTION_SCREENSHOTS;

async function check(browser, viewport) {
  const page = await browser.newPage({ viewport, reducedMotion: "reduce" });
  page.setDefaultTimeout(10000);
  const failure = page.getByTestId("question-failure");
  const composer = page.getByTestId("question-composer");
  const sent = [];
  const errors = [];
  let releaseFollowUp;
  const waitForRelease = new Promise(resolve => { releaseFollowUp = resolve; });
  const capture = name => screenshots && page.screenshot({
    path: join(screenshots, `${viewport.width >= 840 ? "desktop" : "phone"}-${name}.png`),
    caret: "initial",
  });
  page.on("pageerror", error => errors.push(error.message));
  async function chats() {
    if (viewport.width >= 840) return button(page, "Chats").click();
    await button(page, "More").click();
    await button(page.getByRole("dialog"), "Chats").click();
  }
  try {
    await page.goto(url.href);
    await exploreDemo(page);
    const selection = page.waitForResponse(r => new URL(r.url()).pathname === "/api/cases/select");
    await openListedWorkspace(page, sampleName);
    const state = await (await selection).json();
    const [statement, receipt] = state.documents;
    let savedAnswer;
    // Exercise the real UI and skip external inference, even when the server has a key.
    await page.route("**/api/action", async route => {
      const payload = route.request().postDataJSON();
      assert.equal(payload.type, "ask");
      sent.push(payload);
      if (sent.length === 5) await waitForRelease;
      if (sent.length % 2 === 1) {
        await route.fulfill({ status: 503, json: { detail: "Tavomi couldn’t finish this answer." } });
        return;
      }
      const answer = {
        id: "qa-" + sent.length, question: payload.question, chatId: payload.chatId,
        createdAt: "2026-07-05T00:00:00Z", rating: 0,
        sections: payload.selectedIds.length
          ? [{ title: "Selected transactions", text: "One selected payment totaling ₹2,000.", transactionIds: payload.selectedIds }]
          : [{ title: "Dividends", text: "No dividends found in the available records." }],
        coverage: payload.selectedIds.length ? undefined : {
          notice: "Some records were only partly readable.",
          checkedDocumentIds: [statement.id],
          incomplete: [{ documentId: receipt.id, status: "partial", locations: ["Page 2"] }],
        },
      };
      const answers = savedAnswer ? [savedAnswer, answer] : [answer];
      savedAnswer = answer;
      await route.fulfill({ json: { ...state, answers, answerId: answer.id } });
    });

    await button(page, "Transactions").click();
    await page.getByRole("button", { name: /^Select Malligai Jewellers/ }).first().click();
    await capture("transactions");
    await page.getByRole("button", { name: /^View Malligai Jewellers/ }).first().click();
    await button(page.getByRole("dialog"), "Close dialog").click();
    await chats();
    await composer.getByRole("textbox").fill(question);
    await button(composer, "Send question").click();
    await failure.getByText(question, { exact: true }).waitFor();
    assert.deepEqual(sent[0].selectedIds, []);
    assert.deepEqual(sent[0].focus, {});

    await button(composer, "Choose conversation language").click();
    await button(page.getByRole("dialog"), "தமிழ் · Tamil").click();
    await button(failure, "Retry").click();
    const coverage = page.getByTestId("answer-coverage");
    await coverage.getByText("Records checked · " + statement.name).waitFor();
    await coverage.getByText(receipt.name + " · Needs a clearer copy · Page 2").waitFor();
    await failure.waitFor({ state: "hidden" });
    assert.equal(sent[0].language, "en");
    assert.deepEqual(sent[1], sent[0]);

    await button(page, "Transactions").click();
    await button(page, "Ask about selection").click();
    await failure.waitFor();
    assert.equal(sent[2].selectedIds.length, 1);
    assert.equal(sent[2].language, "ta");
    assert.notEqual(sent[2].chatId, sent[0].chatId);
    await button(failure, "Retry").click();
    await failure.waitFor({ state: "hidden" });
    assert.deepEqual(sent[3], sent[2]);
    await page.getByText("One selected payment totaling ₹2,000.").waitFor();
    await capture("selected-answer");

    const input = composer.getByRole("textbox");
    await input.fill("What were these payments for?");
    const surface = () => input.evaluate(element => getComputedStyle(element.parentElement).backgroundColor);
    const enabledSurface = await surface();
    await input.press("Enter");
    await page.getByTestId("question-progress").waitFor();
    const locked = await input.evaluate(element => ({
      readOnly: element.readOnly,
      disabled: element.getAttribute("aria-disabled"),
      focused: element === document.activeElement,
      pointerEvents: getComputedStyle(element).pointerEvents,
      caret: getComputedStyle(element).caretColor,
    }));
    assert.deepEqual(locked, { readOnly: true, disabled: "true", focused: false,
      pointerEvents: "none", caret: "rgba(0, 0, 0, 0)" });
    assert.notEqual(await surface(), enabledSurface);
    await composer.scrollIntoViewIfNeeded();
    await capture("processing-after");
    releaseFollowUp();
    await failure.waitFor();
    assert.equal(await surface(), enabledSurface);
    await input.focus();
    assert.equal(await input.evaluate(element => element === document.activeElement), true);
    await button(page, "All chats").click();
    await page.getByTestId("chat-list-scroll").waitFor();
    await capture("chats");
    assert.deepEqual(errors, []);
  } finally {
    releaseFollowUp();
    await page.context().close();
  }
}

async function run() {
  if (screenshots) await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_EXECUTABLE });
  try {
    for (const viewport of [{ width: 1366, height: 768 }, { width: 390, height: 844 }]) {
      await check(browser, viewport);
      console.log(`PASS ${viewport.width}px — fresh scope, deliberate selections, exact retry, coverage and disabled composer.`);
    }
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
