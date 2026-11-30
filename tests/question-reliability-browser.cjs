const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");
const { button, exploreDemo, openListedWorkspace, sampleName } = require("./browser-entry.cjs");

const url = new URL(process.argv[2] || "http://127.0.0.1:8765");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), "Use a local server.");
const question = "Did this account receive any dividends?";
const selectedQuestion = "What was this payment for?";
const screenshots = process.env.TAVOMI_QUESTION_SCREENSHOTS;

async function check(browser, viewport) {
  const page = await browser.newPage({ viewport, reducedMotion: "reduce" });
  page.setDefaultTimeout(10000);
  const failure = page.getByTestId("question-failure");
  const composer = page.getByTestId("question-composer");
  const scope = page.getByTestId("chat-scope");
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
      if ([1, 3, 5].includes(sent.length)) {
        await route.fulfill({ status: 503, json: { detail: "Tavomi couldn’t finish this answer." } });
        return;
      }
      const answer = {
        id: "qa-" + sent.length, question: payload.question, chatId: payload.chatId,
        createdAt: "2026-07-05T00:00:00Z", rating: 0,
        selectedIds: payload.selectedIds, scope: payload.selectedIds.length ? "selection" : "workspace",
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
    await scope.getByText("All workspace records").waitFor();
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
    await scope.getByText("1 selected transaction").waitFor();
    assert.equal(sent.length, 2, "Opening a selection chat should wait for a question.");
    const input = composer.getByRole("textbox");
    assert.equal(await input.inputValue(), "");
    await input.fill(selectedQuestion);
    await button(page, "All chats").click();
    await scope.getByText("All workspace records").waitFor();
    assert.equal(await input.inputValue(), "", "A selection draft leaked into the Chats composer.");
    await button(page, "Open chat " + selectedQuestion).click();
    await page.reload();
    await scope.getByText("1 selected transaction").waitFor();
    assert.equal(await input.inputValue(), selectedQuestion);
    await button(composer, "Send question").click();
    await failure.waitFor();
    assert.equal(sent[2].selectedIds.length, 1);
    assert.equal(sent[2].language, "ta");
    assert.notEqual(sent[2].chatId, sent[0].chatId);
    await button(failure, "Retry").click();
    await failure.waitFor({ state: "hidden" });
    assert.deepEqual(sent[3], sent[2]);
    await page.getByText("One selected payment totaling ₹2,000.").waitFor();
    await button(page, "Read aloud").waitFor();
    assert.equal(await button(page, "Copy").count(), 0);
    await button(page, "More answer actions").click();
    await button(page, "Copy").waitFor();
    await button(page, "More answer actions").click();
    await capture("selected-answer");

    await input.fill("What were these payments for?");
    const surface = () => input.evaluate(element => getComputedStyle(element.parentElement).backgroundColor);
    const enabledSurface = await surface();
    const followUp = page.waitForRequest(r => r.method() === "POST" && new URL(r.url()).pathname === "/api/action");
    await input.press("Enter");
    await page.getByTestId("question-progress").waitFor();
    const selectedFollowUp = (await followUp).postDataJSON();
    assert.deepEqual(selectedFollowUp.selectedIds, sent[2].selectedIds);
    assert.equal(selectedFollowUp.chatId, sent[2].chatId);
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
    const beforeScroll = await composer.boundingBox();
    const thread = page.getByTestId("chat-thread-scroll");
    await thread.evaluate(el => { el.scrollTop = 0; });
    const afterScroll = await composer.boundingBox();
    assert.equal(afterScroll.y, beforeScroll.y, "Scrolling the thread moved the composer.");
    await thread.evaluate(el => { el.scrollTop = el.scrollHeight; });
    await capture("processing-after");
    releaseFollowUp();
    await failure.waitFor();
    assert.equal(await surface(), enabledSurface);
    await input.focus();
    assert.equal(await input.evaluate(element => element === document.activeElement), true);
    await button(page, "All chats").click();
    await page.getByTestId("chat-list-scroll").waitFor();
    assert.equal(await input.inputValue(), "", "A failed follow-up leaked into the Chats composer.");
    await capture("chats");
    await button(page, "Open chat " + selectedQuestion).click();
    assert.equal(await input.inputValue(), "What were these payments for?");
    await button(scope, "Search all records").click();
    await scope.getByText("All workspace records").waitFor();
    await button(failure, "Retry").click();
    await page.getByText("What were these payments for?", { exact: true }).waitFor();
    await page.getByTestId("question-progress").waitFor({ state: "hidden" });
    assert.deepEqual(sent[5], selectedFollowUp);
    await scope.getByText("All workspace records").waitFor();
    await input.fill("Did Appa receive a dividend?");
    await button(composer, "Send question").click();
    await page.getByText("No dividends found in the available records.", { exact: true }).waitFor();
    await failure.waitFor({ state: "hidden" });
    assert.deepEqual(sent[6].selectedIds, []);
    assert.equal(sent[6].chatId, sent[2].chatId);
    assert.notEqual(sent[6].requestId, sent[4].requestId);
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
      console.log(`PASS ${viewport.width}px — scoped follow-ups, explicit widening, draft isolation, pinned composer and retry.`);
    }
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
