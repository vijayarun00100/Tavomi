// Run from Tavomi: node tests/sample-story-browser.cjs http://127.0.0.1:5173
// TAVOMI_DEMO_SCREENSHOTS=/path/to/folder saves the main steps at each size.
const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");
const {
  button,
  exploreDemo,
  openListedWorkspace,
  sampleName,
} = require("./browser-entry.cjs");

const preview = new URL(process.argv[2] || "http://127.0.0.1:5173");
assert.ok(
  ["localhost", "127.0.0.1", "[::1]"].includes(preview.hostname),
  "Use a local preview.",
);
const screenshots = process.env.TAVOMI_DEMO_SCREENSHOTS;
const question = "Which payment needs a receipt?";
const julyRow = "View Malligai Jewellers, ₹2,000, 5 Jul 2026";

// Phones keep three pages in the bottom bar and the rest under More.
async function open(page, name) {
  const inBar = ["Overview", "Documents", "Transactions"].includes(name);
  if (page.viewportSize().width < 840 && !inBar) {
    await button(page, "More").click();
    await button(page.getByRole("dialog"), name).click();
  } else await button(page, name).click();
}

async function capture(page, name) {
  if (!screenshots) return;
  const size = page.viewportSize().width;
  await page.screenshot({ path: join(screenshots, `${size}-${name}.png`) });
}

async function closeDialog(page) {
  await button(page.getByRole("dialog"), "Close dialog").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
}

async function checkWidth(page, phase) {
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - innerWidth,
  );
  assert.equal(extra, 0, phase + " overflows horizontally.");
}

async function checkStory(page) {
  for (const label of ["Needs a receipt", "Jeweller payments", "Whom to contact"])
    await button(page, "Ask about " + label).waitFor();

  // The overview card and the "needs a receipt" answer point at the same row.
  await page.getByText("Payment to check", { exact: true }).waitFor();
  await capture(page, "1-overview");
  await button(page, "Review payment evidence").click();
  const card = page.getByRole("dialog");
  await card.getByText("TVM-G0705", { exact: true }).waitFor();
  await card.getByText("5 Jul 2026", { exact: true }).waitFor();
  await closeDialog(page);

  await button(page, "Ask about Needs a receipt").click();
  await page.getByText(/5 Jul 2026 · Malligai Jewellers · ₹2,000/).waitFor();
  await button(page, "Add July demo receipt").waitFor();
  await button(page, "Show Transactions transactions").click();
  await button(page, julyRow).waitFor();
  await checkWidth(page, "The answer");
  await capture(page, "2-answer");

  await open(page, "Documents");
  await button(page, "Add receipt with another reference").click();
  await page.getByText(/Its reference differs/).waitFor();
  await button(page, "Add receipt with another reference").waitFor({
    state: "hidden",
  });
  await checkWidth(page, "Documents");
  await capture(page, "3-documents");
  await open(page, "Transactions");
  await button(page, julyRow).click();
  await page.getByRole("dialog").getByText("Reference differs").click();
  await page.getByRole("dialog").getByText(/TVM-R0705/).waitFor();
  await capture(page, "4-reference-differs");
  await closeDialog(page);

  await open(page, "Chats");
  await button(page, "Open chat " + question).click();
  await page.getByText(/the payment references differ/).waitFor();
  await button(page, "Add July demo receipt").click();
  await page.getByText(/July repair receipt added/).waitFor();
  await open(page, "Chats");
  await button(page, "Open chat " + question).click();
  await page
    .getByText(
      "New evidence: July repair receipt.txt documents the 5 Jul 2026 ₹2,000 payment to Malligai Jewellers as a repair.",
    )
    .waitFor();
  assert.equal(await button(page, "Add July demo receipt").count(), 0);
  await checkWidth(page, "The updated answer");
  await capture(page, "5-updated-answer");
  await button(page, "Read aloud").click();
  await page.waitForFunction(() => window.qaSpoken.length);
  assert.match(
    await page.evaluate(() => window.qaSpoken[0]),
    /^New evidence: July repair receipt\.txt/,
  );
  await button(page, "Stop reading").click();
  await button(page, "View payment").click();
  await page.getByRole("dialog").getByText("TVM-G0705").waitFor();
  await closeDialog(page);
}

async function checkChats(page) {
  const input = page.getByRole("textbox", {
    name: "Your question or editable voice transcript",
  });
  async function say(words) {
    await input.fill(words);
    const reply = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/action",
    );
    await button(page, "Send question").click();
    assert.equal((await reply).status(), 200);
    await page.getByRole("button", { name: "All chats", exact: true }).waitFor();
  }
  await open(page, "Chats");
  await button(page, "Open chat " + question).click();
  await say("What does the May receipt say?");
  // Both turns of the chat stay on screen.
  await page.getByText(question, { exact: true }).waitFor();
  await page.getByText(/reference TVM-G0505/).waitFor();
  await checkWidth(page, "A chat");
  await capture(page, "6-chat");
  await open(page, "Chats");
  await button(page, "Open chat " + question).waitFor();
  assert.equal(await button(page, "New chat").count(), 0);
  await say("What was the biggest payment?");
  assert.equal(await page.getByText(question, { exact: true }).count(), 0);
  await open(page, "Chats");
  await button(page, "Open chat What was the biggest payment?").waitFor();
  await page.getByText(/2 questions/).waitFor();
  await capture(page, "7-chats");
  await checkPinnedComposer(page);
}

async function checkPinnedComposer(page) {
  const viewport = page.viewportSize();
  await page.setViewportSize({ ...viewport, height: 420 });
  try {
    const list = page.getByTestId("chat-list-scroll");
    const composer = page.getByTestId("question-composer");
    const before = await composer.boundingBox();
    assert.ok(before.y + before.height <= 421, "The composer must fit above the bottom of the window.");
    const scrolled = await list.evaluate((element) => {
      element.scrollTop = element.scrollHeight;
      return element.scrollTop;
    });
    assert.ok(scrolled > 0, "The chat list must scroll in a short window.");
    const after = await composer.boundingBox();
    const beforeBottom = before.y + before.height;
    const afterBottom = after.y + after.height;
    assert.ok(
      Math.abs(afterBottom - beforeBottom) <= 1,
      `Scrolling chats moved the composer’s bottom edge from ${beforeBottom} to ${afterBottom}.`,
    );
  } finally {
    await page.setViewportSize(viewport);
  }
}

async function checkReset(page, originalDocumentCount) {
  await open(page, "Documents");
  await button(page, "Reset sample").click();
  const confirm = page.getByRole("dialog");
  await confirm.getByText("Start the sample again?").waitFor();
  const session = page.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/session/demo",
  );
  await button(confirm, "Start again").click();
  assert.equal((await session).status(), 200);
  await button(page, `Case documents, ${originalDocumentCount}`).waitFor();
  await button(page, "Chats, 0").waitFor();
  await capture(page, "6-after-reset");
}

// A stand-in voice that records what read-aloud was asked to say.
function recordSpeech() {
  window.qaSpoken = [];
  window.SpeechSynthesisUtterance = class {
    constructor(text) {
      this.text = text;
    }
  };
  Object.defineProperty(window, "speechSynthesis", {
    configurable: true,
    value: {
      getVoices: () => [{ lang: "en-IN" }],
      cancel() {},
      speak: (utterance) => window.qaSpoken.push(utterance.text),
    },
  });
}

// A stand-in recognizer: it listens until Stop, then hears the demo question.
function fakeRecognition(transcript) {
  window.SpeechRecognition = window.webkitSpeechRecognition = class {
    start() {
      window.qaRecognitionLanguage = this.lang;
      setTimeout(() => this.onstart?.());
    }
    stop() {
      const result = Object.assign([{ transcript }], { isFinal: true });
      this.onresult?.({ results: [result] });
      this.onend?.();
    }
    abort() {}
  };
}

function noRecognition() {
  window.SpeechRecognition = window.webkitSpeechRecognition = undefined;
}

async function checkBrowserVoice(page) {
  await open(page, "Chats");
  const asks = [];
  page.on("request", (request) => {
    if (request.postDataJSON?.()?.type === "ask") asks.push(request);
  });
  const start = button(page, "Start voice input");
  const input = page.getByRole("textbox", {
    name: "Your question or editable voice transcript",
  });
  await start.getByText("Tap to speak", { exact: true }).waitFor();
  await start.click();
  await page
    .getByText("Listening with your browser’s speech recognition")
    .waitFor();
  const notice = page.getByText(/speech service processes this audio/);
  const composer = await page.getByTestId("question-composer").boundingBox();
  const words = await notice.boundingBox();
  const dock = await page.getByTestId("recording-dock").boundingBox();
  assert.ok(
    words.x >= composer.x &&
      words.x + words.width <= composer.x + composer.width + 1,
    "The audio notice is clipped by the question box.",
  );
  assert.ok(dock.y >= composer.y + composer.height, "The recording controls overlap the composer.");
  await capture(page, "7-listening");
  await button(page, "Cancel recording").click();
  await start.waitFor();
  assert.equal(await input.inputValue(), "", "Cancel kept a transcript.");

  await start.click();
  await button(page, "Stop microphone").click();
  await page.getByText("Review your question, then send it.").waitFor();
  assert.equal(await input.inputValue(), question);
  assert.equal(await page.evaluate(() => window.qaRecognitionLanguage), "en-IN");
  assert.equal(asks.length, 0, "Dictation must wait for Send.");
  await button(page, "Send question").click();
  await page.getByText(/5 Jul 2026 · Malligai Jewellers · ₹2,000/).waitFor();
  assert.equal(asks.length, 1);
}

async function checkWithoutRecognition(page) {
  const start = button(page, "Start voice input");
  await start.getByText("Dictate", { exact: true }).waitFor();
  await start.click();
  await page
    .getByText(/Voice input isn’t set up in this version yet/)
    .waitFor();
  await capture(page, "8-dictate");
}

// Opens the sample in a fresh browser and fails on any console error.
async function inSample(browser, viewport, check, initScript) {
  const context = await browser.newContext({
    viewport,
    reducedMotion: "reduce",
  });
  context.setDefaultTimeout(15000);
  try {
    if (initScript) await context.addInitScript(initScript, question);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    await page.goto(preview.href);
    const session = await exploreDemo(page);
    await openListedWorkspace(page, sampleName);
    await check(page, session.state.documents.length);
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

async function runAt(browser, viewport) {
  const story = async (page, originalDocumentCount) => {
    await checkStory(page);
    await checkChats(page);
    await checkReset(page, originalDocumentCount);
  };
  await inSample(browser, viewport, story, recordSpeech);
  const features = await (
    await fetch(new URL("/api/features", preview))
  ).json();
  if (features.voiceProvider) {
    console.log("SKIP browser voice checks: this server has a speech key.");
  } else {
    await inSample(browser, viewport, checkBrowserVoice, fakeRecognition);
    await inSample(browser, viewport, checkWithoutRecognition, noRecognition);
  }
  console.log(
    `PASS ${viewport.width}px — sample story, both receipts, change note, sample reset and voice without a key.`,
  );
}

async function run() {
  if (screenshots) await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_EXECUTABLE
      ? { executablePath: process.env.CHROME_EXECUTABLE }
      : {}),
  });
  try {
    await runAt(browser, { width: 1366, height: 768 });
    await runAt(browser, { width: 390, height: 844 });
  } finally {
    await browser.close();
  }
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
