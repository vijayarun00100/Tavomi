// Run against a local Tavomi preview with Playwright installed. Uses a fresh demo session.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const {
  exploreDemo,
  openListedWorkspace,
  sampleName,
} = require("./browser-entry.cjs");

const {
  provideGeneratedMicrophone,
  verifyPcmLevels,
  assertRecordedLevels,
} = require("./voice-levels.cjs");

const screenshots = process.env.TAVOMI_VOICE_SCREENSHOTS;

async function assertNoRecordingDock(page) {
  await page.getByTestId("recording-dock").waitFor({ state: "detached" });
  assert.equal(await page.getByTestId("voice-level-meter").count(), 0);
}

async function assertRecordingDock(page, phone) {
  const dock = page.getByTestId("recording-dock");
  await dock
    .getByRole("button", { name: "Cancel recording", exact: true })
    .waitFor();
  await dock
    .getByRole("button", { name: "Stop microphone", exact: true })
    .waitFor();
  assert.equal(
    await page
      .getByRole("button", { name: "Stop microphone", exact: true })
      .count(),
    1,
    "The recording has one finish action.",
  );
  const box = await dock.boundingBox();
  const pill = await dock.getByTestId("recording-pill").boundingBox();
  assert.ok(
    pill &&
      pill.width >= 115 &&
      pill.width <= 145 &&
      pill.height >= 30 &&
      pill.height <= 36,
    "The visible recording pill must remain compact; observed " +
      JSON.stringify(pill),
  );
  for (const name of ["Cancel recording", "Stop microphone"]) {
    const hit = await dock
      .getByRole("button", { name, exact: true })
      .boundingBox();
    assert.ok(
      hit && hit.width >= 44 && hit.height >= 44,
      name + " must retain a 44×44 hit target.",
    );
  }
  const { width, height } = page.viewportSize();
  assert.ok(box.width > 0 && box.x >= 0 && box.x + box.width <= width + 1);
  assert.ok(
    Math.abs(box.x + box.width / 2 - width / 2) <= 3,
    "The recording dock should be centered.",
  );
  if (phone) {
    const nav = await page
      .getByRole("button", { name: "Overview", exact: true })
      .boundingBox();
    assert.ok(
      nav && nav.y - box.y - box.height >= 0 && nav.y - box.y - box.height < 35,
      "The phone recording dock should sit directly above navigation.",
    );
  } else {
    assert.ok(
      Math.abs(height - box.y - box.height - 16) <= 3,
      "The desktop recording dock should be 16px above the viewport bottom.",
    );
  }
}

async function assertWebTypingAvailable(page, input) {
  await input.waitFor();
  assert.equal(
    await input.isEditable(),
    true,
    "The web overview editor should accept typing directly.",
  );
  assert.equal(
    await page
      .getByRole("button", { name: "Type a question", exact: true })
      .count(),
    0,
  );
}

async function run(viewport) {
  const preview = new URL(process.argv[2] || "http://127.0.0.1:5173");
  assert.ok(
    ["127.0.0.1", "localhost", "[::1]"].includes(preview.hostname),
    "Use a local preview.",
  );
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_EXECUTABLE
      ? { executablePath: process.env.CHROME_EXECUTABLE }
      : {}),
  });
  const errors = [];
  let page;
  try {
    page = await browser.newPage({
      viewport,
      reducedMotion: "no-preference",
      serviceWorkers: "block",
      ...(viewport.width < 700
        ? {
            userAgent:
              "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
          }
        : {}),
    });
    page.setDefaultTimeout(10000);
    const asks = [];
    let uploadRequests = 0,
      fileChooserOpenings = 0;
    page.on("filechooser", () => {
      fileChooserOpenings++;
    });
    page.on("response", (response) => {
      const path = new URL(response.url()).pathname;
      if (
        path.startsWith("/api/") &&
        !(path === "/api/voice" && response.status() === 409) &&
        response.status() >= 400
      )
        errors.push(path + " returned " + response.status());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      const path = new URL(request.url()).pathname;
      if (path === "/api/upload") uploadRequests++;
      if (path === "/api/action") {
        const payload = request.postDataJSON();
        if (payload?.type === "ask") asks.push(payload);
      }
    });
    let advertised = { voiceProvider: "wispr", wispr: true };
    let replyText = "Show gold scheme";
    let replyStatus = 200;
    let holdReply;
    let holdAnswer;
    let activeQuestion;
    const recordings = [];
    await page.route("**/*", async (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (holdAnswer && url.pathname === "/api/action" && req.postDataJSON()?.type === "ask") {
        activeQuestion = { id: req.postDataJSON().requestId, headers: req.headers() };
        await holdAnswer;
        return route.continue();
      }
      if (activeQuestion && url.pathname === `/api/questions/${activeQuestion.id}/progress`) {
        assert.equal(req.headers().authorization, activeQuestion.headers.authorization);
        assert.equal(req.headers()["x-tavomi-case"], activeQuestion.headers["x-tavomi-case"]);
        return route.fulfill({ json: { activity: "Searching for gold scheme records…" } });
      }
      if (url.pathname === "/api/voice") {
        assert.equal(url.origin, preview.origin);
        assert.equal(req.method(), "POST");
        assert.equal(req.headers()["content-type"], "audio/wav");
        assert.equal(url.searchParams.get("provider"), "wispr");
        recordings.push({
          language: url.searchParams.get("language"),
          data: req.postDataBuffer(),
        });
        if (holdReply) await holdReply;
        return route.fulfill({
          status: replyStatus,
          json:
            replyStatus === 200
              ? { text: replyText }
              : { detail: "Wispr Flow is no longer configured." },
        });
      }
      if (
        req.headers()["content-type"]?.startsWith("audio/") ||
        (!["GET", "HEAD"].includes(req.method()) &&
          url.origin !== preview.origin)
      ) {
        errors.push("Unexpected audio upload or external request");
        return route.abort();
      }
      if (url.pathname === "/api/features") {
        const response = await route.fetch();
        return route.fulfill({
          response,
          json: { ...(await response.json()), ...advertised },
        });
      }
      return route.continue();
    });
    await page.addInitScript(provideGeneratedMicrophone);
    // Lets the installed-Flow cases act like a browser without speech recognition.
    await page.addInitScript(() => {
      if (localStorage.getItem("qaNoRecognition"))
        window.SpeechRecognition = window.webkitSpeechRecognition = undefined;
    });
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (value) => {
            window.qaClipboard = value;
          },
        },
      });
    });
    await page.goto(preview.href);
    await exploreDemo(page);
    await openListedWorkspace(page, sampleName);
    const button = (name) => page.getByRole("button", { name, exact: true });
    const input = page.getByRole("textbox", {
      name: "Your question or editable voice transcript",
    });
    async function capture(phase) {
      if (!screenshots) return;
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({
        path: join(screenshots, viewport.width + "-" + phase + ".png"),
      });
    }
    await assertWebTypingAvailable(page, input);
    assert.equal(await input.inputValue(), "");
    await assertNoRecordingDock(page);
    await button("Start voice input")
      .getByText("Speak", { exact: true })
      .waitFor();
    const consent = /Wispr Flow transcribes your audio/i;
    await page.getByText(consent).waitFor();
    assert.equal(await page.evaluate(() => window.qaMicRequests), 0);
    await capture("idle");
    async function selectLanguage(label) {
      await button("Choose conversation language").click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: label })
        .click();
    }
    async function waitForTranscript(value) {
      await page.waitForFunction(
        (expected) =>
          document.querySelector(
            '[aria-label="Your question or editable voice transcript"]',
          )?.value === expected,
        value,
      );
    }
    async function streamEnded() {
      await page.waitForFunction(() =>
        window.qaTone?.stream
          .getTracks()
          .every((track) => track.readyState === "ended"),
      );
    }
    const start = button("Start voice input");
    const stop = button("Stop microphone");
    async function finishBriefRecording() {
      await start.click();
      await stop.waitFor();
      // Running audio time ensures the real worklet has received data before finishing.
      await page.waitForFunction(
        () => window.qaTone?.context.currentTime > 0.3,
      );
      await stop.click();
    }
    async function overviewScroll() {
      return page.getByTestId("question-composer").evaluate((control) => {
        for (let el = control.parentElement; el; el = el.parentElement) {
          if (
            /auto|scroll/.test(getComputedStyle(el).overflowY) &&
            el.scrollHeight > el.clientHeight
          )
            return el.scrollTop;
        }
        return document.scrollingElement.scrollTop;
      });
    }
    async function cancelRecognisedSpeech(keyboard) {
      const start = button("Start voice input");
      const before = await overviewScroll();
      if (keyboard) await start.press("Enter");
      else {
        // Locator.click may scroll its ancestor before dispatching the pointer event.
        const box = await start.boundingBox();
        assert.ok(box && box.y >= 0 && box.y + box.height <= viewport.height);
        await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      }
      const dock = page.getByTestId("recording-dock");
      const cancel = dock.getByRole("button", {
        name: "Cancel recording",
        exact: true,
      });
      const finish = dock.getByRole("button", {
        name: "Stop microphone",
        exact: true,
      });
      await cancel.waitFor();
      if (keyboard) {
        await page.waitForFunction(
          () =>
            document.activeElement?.getAttribute("aria-label") ===
            "Stop microphone",
        );
        await page.keyboard.press("Escape");
      } else {
        assert.equal(
          await finish.evaluate((el) => el === document.activeElement),
          false,
          "Pointer recording stole focus.",
        );
        await page.getByText(/^0:0[1-9]$/).waitFor({ timeout: 4500 });
        const after = await overviewScroll();
        if (screenshots) {
          await page.evaluate(() =>
            window.qaTone.gain.gain.setValueAtTime(
              0.07,
              window.qaTone.context.currentTime,
            ),
          );
          await page.waitForFunction(
            () =>
              document
                .querySelectorAll('[data-testid="voice-level-bar"]')[6]
                ?.getBoundingClientRect().height > 5,
          );
          await capture("listening");
        }
        assert.ok(
          Math.abs(after - before) <= 1,
          "Starting recording moved the overview scroll position from " +
            before +
            "px to " +
            after +
            "px.",
        );
        await cancel.click();
      }
      await assertNoRecordingDock(page);
      await streamEnded();
      assert.equal(
        recordings.length,
        0,
        "Cancelled audio reached the Wispr endpoint.",
      );
      assert.equal(asks.length, 0);
    }
    await cancelRecognisedSpeech(false);
    await assertWebTypingAvailable(page, input);
    assert.equal(
      await input.inputValue(),
      "",
      "Cancellation must preserve the editor contents.",
    );
    const typedDraft = "Check my fictional June payment.";
    await input.fill(typedDraft);
    await cancelRecognisedSpeech(true);
    await input.waitFor();
    assert.equal(
      await input.inputValue(),
      typedDraft,
      "Cancelling should discard dictation and preserve the earlier typed draft.",
    );
    await input.fill("");
    await selectLanguage(viewport.width < 700 ? /Tamil/ : /Hindi/);
    const chosenLanguage = viewport.width < 700 ? "ta" : "hi";
    await page.evaluate(() => {
      window.qaHoldStart = true;
    });
    await start.click();
    await page.getByText("Opening mic…", { exact: true }).waitFor();
    await assertNoRecordingDock(page);
    await page.waitForFunction(
      () => typeof window.qaStartCapture === "function",
    );
    await page.evaluate(() => {
      window.qaHoldStart = false;
      window.qaStartCapture();
    });
    await stop.waitFor();
    await assertRecordingDock(page, viewport.width < 700);
    await page.getByText(/Listening with Wispr Flow/).waitFor();
    await verifyPcmLevels(page);
    let releaseReply;
    holdReply = new Promise((resolve) => {
      releaseReply = resolve;
    });
    await stop.click();
    await page.getByText("Transcribing…", { exact: true }).waitFor();
    await assertNoRecordingDock(page);
    assert.equal(await input.isVisible(), true);
    releaseReply();
    holdReply = null;
    await waitForTranscript(replyText);
    assert.equal(recordings.length, 1);
    assert.equal(recordings[0].language, chosenLanguage);
    assertRecordedLevels(recordings[0].data);
    await streamEnded();
    assert.equal(await page.evaluate(() => window.qaRecognizers), 0);
    assert.equal(
      asks.length,
      0,
      "Stopping dictation must allow review before sending.",
    );
    await capture("review");
    await selectLanguage(/English/);
    await input.fill("Show gold scheme and repairs for ABCDE1234F");
    let releaseAnswer;
    holdAnswer = new Promise((resolve) => { releaseAnswer = resolve; });
    if (viewport.width < 700) await button("Send question").click();
    else await input.press("Enter");
    const progress = page.getByTestId("question-progress");
    try {
      await progress.filter({ hasText: "Checking your records" }).waitFor();
      await progress.filter({ hasText: "Searching for gold scheme records…" }).waitFor();
    } finally {
      releaseAnswer();
      holdAnswer = null;
    }
    await button("More answer actions").waitFor();
    await progress.waitFor({ state: "hidden" });
    activeQuestion = null;
    assert.equal(asks.length, 1);
    assert.equal(
      await page
        .getByText(/₹4,000/)
        .first()
        .isVisible(),
      true,
    );
    await button("More answer actions").click();
    await button("Copy").click();
    await page.waitForFunction(() => window.qaClipboard?.includes("₹4,000"));
    assert.doesNotMatch(
      await page.evaluate(() => window.qaClipboard),
      /ABCDE1234F/,
    );
    const rated = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/action" &&
        response.request().postDataJSON()?.type === "rate",
    );
    await button("Helpful").click();
    assert.equal((await rated).status(), 200);
    await page.reload();
    await button("All chats").click();
    await page
      .getByRole("button", { name: /^Open chat Show gold scheme/ })
      .click();
    await button("More answer actions").click();
    const cleared = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/action" &&
        response.request().postDataJSON()?.type === "rate",
    );
    await button("Helpful").click();
    const clearedRating = await cleared;
    assert.equal(
      clearedRating.request().postDataJSON().rating,
      0,
      "Reopened answer must retain the previous Helpful vote.",
    );
    assert.equal((await clearedRating.json()).answers.at(-1).rating, 0);
    // Answers have a separate compact composer. Its disclosure must precede capture.
    const compact = page.getByTestId("question-composer");
    await compact.getByText(consent).waitFor();
    await compact.getByRole("textbox").waitFor();
    replyStatus = 409;
    const beforeStale = recordings.length;
    await finishBriefRecording();
    await page
      .getByText(/(changed|no longer configured|unavailable)/i)
      .last()
      .waitFor();
    await assertNoRecordingDock(page);
    assert.equal(
      recordings.length,
      beforeStale + 1,
      "A stale Wispr request must not retry with another provider.",
    );
    assert.equal(recordings.at(-1).language, "en");
    assert.equal(await page.evaluate(() => window.qaRecognizers), 0);
    replyStatus = 200;
    await button("Overview").click();
    await assertWebTypingAvailable(page, input);
    const beforeDenied = recordings.length;
    // A previously configured workspace must re-check the provider before asking for audio.
    const micCount = await page.evaluate(() => window.qaMicRequests);
    advertised = { voiceProvider: null, wispr: false };
    await start.click();
    await page.getByText(/in-app Wispr Flow is unavailable/i).waitFor();
    assert.equal(await page.evaluate(() => window.qaMicRequests), micCount);
    assert.equal(recordings.length, beforeDenied);
    advertised = { voiceProvider: "wispr", wispr: true };
    await page.evaluate(() => {
      window.qaDenyMic = true;
    });
    await start.click();
    await page
      .getByText(/microphone access (is blocked|was denied)/i)
      .waitFor();
    assert.equal(recordings.length, beforeDenied);
    await assertNoRecordingDock(page);
    await assertWebTypingAvailable(page, input);
    await input.fill("Show jewellers");
    assert.equal(await button("Send question").isEnabled(), true);
    await input.fill("I feel low today");
    await button("Send question").click();
    await page.getByText("Go at your pace", { exact: true }).waitFor();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Take a Moment", exact: true })
      .click();
    await page.getByText("Take your time.", { exact: true }).waitFor();
    await button("Back to my question").click();
    await assertWebTypingAvailable(page, input);
    await input.fill("I want to hurt myself");
    await button("Send question").click();
    await page.getByText("Reach a person now", { exact: true }).waitFor();
    assert.equal(
      asks.length,
      1,
      "Private support messages must stay outside saved financial questions.",
    );
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload();
    await button("Overview").click();
    await button("Start voice input").click();
    await button("Stop microphone").waitFor();
    await verifyPcmLevels(page, true);
    await button("Cancel recording").click();
    await streamEnded();
    await button("Switch workspace").click();
    await page
      .getByRole("textbox", { name: "Workspace name" })
      .fill("Fictional first statement");
    await button("Create workspace").click();
    await button("Start voice input").waitFor();
    await assertWebTypingAvailable(page, input);
    assert.equal(await input.inputValue(), "");
    replyText = "Add a bank statement";
    await finishBriefRecording();
    await waitForTranscript(replyText);
    const chooseFile = page
      .getByRole("dialog")
      .getByRole("button", { name: "Choose a fictional file", exact: true });
    assert.equal(
      await chooseFile.isVisible(),
      false,
      "Reviewing the transcript should precede choosing a file.",
    );
    await button("Send question").click();
    await chooseFile.waitFor();
    assert.equal(
      asks.length,
      1,
      "The add-statement command should open the chooser without saving a financial question.",
    );
    assert.equal(
      uploadRequests,
      0,
      "The add-statement command uploaded without a file selection.",
    );
    assert.equal(
      fileChooserOpenings,
      0,
      "Only the explicit Choose a fictional file action should open a system file chooser.",
    );
    await button("Close dialog").click();
    await assertWebTypingAvailable(page, input);
    assert.equal(
      await input.inputValue(),
      "",
      "Submitting the upload command should clear the visible editor.",
    );
    for (const config of [
      { voiceProvider: null, wispr: false },
      { voiceProvider: "unsupported-legacy-provider", wispr: true },
    ]) {
      advertised = config;
      const android = viewport.width < 700 && Boolean(config.voiceProvider);
      if (android) {
        await page.addInitScript(() =>
          Object.defineProperty(navigator, "userAgent", {
            configurable: true,
            value:
              "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome Mobile Safari/537.36",
          }),
        );
      }
      // An unsupported server provider keeps browser recognition out on its own.
      if (!config.voiceProvider)
        await page.evaluate(() => localStorage.setItem("qaNoRecognition", "1"));
      else
        await page.evaluate(() => localStorage.removeItem("qaNoRecognition"));
      await page.reload();
      await button("Switch workspace").click();
      await openListedWorkspace(page, sampleName);
      await start.getByText("Dictate", { exact: true }).waitFor();
      const draft = "Review fictional June receipts";
      await input.fill(draft);
      const before = recordings.length;
      await start.click();
      await page
        .getByText(
          android
            ? /floating Wispr Flow bubble/
            : viewport.width < 700
              ? /Wispr Flow keyboard/
              : /Wispr Flow desktop shortcut/,
        )
        .last()
        .waitFor();
      await page.waitForFunction(
        () =>
          document.activeElement?.getAttribute("aria-label") ===
          "Your question or editable voice transcript",
      );
      await assertNoRecordingDock(page);
      assert.equal(await page.evaluate(() => window.qaMicRequests), 0);
      assert.equal(await page.evaluate(() => window.qaRecognizers), 0);
      assert.equal(recordings.length, before);
      assert.equal(await input.inputValue(), draft);
      assert.equal(await button("Send question").isEnabled(), true);
      if (!config.voiceProvider) {
        if (viewport.width < 700)
          await button("More").click();
        await button("Chats").click();
        await page
          .getByRole("button", { name: /^Open chat Show gold scheme/ })
          .click();
        assert.equal(await input.inputValue(), "", "The case draft must stay outside the saved chat.");
        await start.getByText("Dictate", { exact: true }).waitFor();
        await start.click();
        await page.waitForFunction(
          () =>
            document.activeElement?.getAttribute("aria-label") ===
            "Your question or editable voice transcript",
        );
        await input.fill("");
        await page.keyboard.insertText("Show my fictional recurring payments");
        assert.equal(
          await input.inputValue(),
          "Show my fictional recurring payments",
        );
        assert.equal(await button("Send question").isEnabled(), true);
        assert.equal(
          await page.evaluate(
            () => window.qaMicRequests + window.qaRecognizers,
          ),
          0,
        );
        assert.equal(recordings.length, before);
      }
    }
    assert.deepEqual(errors, []);
    console.log(
      "PASS",
      viewport.width +
        "px Chromium — always-visible web editor, dictation, Wispr PCM, offline editor, stale provider handling, source-driven levels and reduced motion, review/edit, live question progress, single send, masked copy, saved feedback and private support routing.",
    );
  } catch (error) {
    console.error(
      "Page errors:",
      errors,
      "Visible text:",
      (await page?.locator("body").innerText())?.slice(0, 700),
    );
    throw error;
  } finally {
    await browser.close();
  }
}
(async () => {
  if (screenshots) await mkdir(screenshots, { recursive: true });
  await run({ width: 390, height: 844 });
  await run({ width: 1440, height: 950 });
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
