// Run from Tavomi: node tests/tour-browser.cjs http://127.0.0.1:5173
// TAVOMI_TOUR_SCREENSHOTS=/path/to/folder saves the five pages at each size.
const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");
const {
  exploreDemo,
  openListedWorkspace,
  sampleName,
  signedName,
  simulateGoogle,
} = require("./browser-entry.cjs");

const preview = new URL(process.argv[2] || "http://127.0.0.1:5173");
assert.ok(
  ["localhost", "127.0.0.1", "[::1]"].includes(preview.hostname),
  "Use a local preview.",
);
const screenshots = process.env.TAVOMI_TOUR_SCREENSHOTS;
const phone = { width: 390, height: 844 };
const desktop = { width: 1440, height: 950 };
const pages = [
  ["Overview", "button", "Start voice input"],
  ["Documents", "button", "Choose a file"],
  ["Transactions", "textbox", "Search transactions"],
  ["Saved answers", "textbox", "Find a saved answer"],
  ["Visit notes", "button", "New note"],
];

function records(state) {
  return Object.fromEntries(
    ["documents", "transactions", "answers", "notes"].map((key) => [
      key,
      state[key],
    ]),
  );
}

async function runCase(browser, viewport, empty) {
  const page = await browser.newPage({
    viewport,
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
  });
  page.setDefaultTimeout(10000);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const errors = [],
    writes = [];
  let auth, original;
  const size = viewport === desktop ? "desktop" : "phone";
  const url = (path) => new URL("/api/" + path, preview).href;

  async function state() {
    const response = await page.request.get(url("state"), { headers: auth });
    assert.equal(response.status(), 200);
    return response.json();
  }

  async function assertStep(index, capture = false) {
    const [name, role, label] = pages[index];
    const target = page.getByRole(role, { name: label, exact: true });
    const coach = page.getByTestId("case-tour-coach");
    const ring = page.getByTestId("tour-target");
    await target.waitFor();
    await coach.getByRole("heading").waitFor();
    await ring.waitFor();
    await coach
      .getByRole("button", { name: "Skip tour", exact: true })
      .waitFor();
    assert.equal(
      await coach.evaluate((el) => !!el.closest('[role="dialog"]')),
      false,
      "Tour should run beside the actual page controls.",
    );
    assert.ok(
      await target.evaluate((el) =>
        document
          .querySelector('[data-testid="tour-target"]')
          .parentElement.contains(el),
      ),
      name + " highlights the wrong control.",
    );
    await page.waitForFunction(
      () => {
        const coach = document
          .querySelector('[data-testid="case-tour-coach"]')
          .getBoundingClientRect();
        const target = document
          .querySelector('[data-testid="tour-target"]')
          .getBoundingClientRect();
        const visible = (r) =>
          r.top < innerHeight &&
          r.bottom > 0 &&
          r.left < innerWidth &&
          r.right > 0;
        return visible(coach) && visible(target);
      },
      undefined,
      { timeout: 4000 },
    );
    if (index === 1)
      await (
        empty
          ? page.getByText("Your case has no documents yet", { exact: true })
          : button("Inspect May scheme receipt.txt")
      ).waitFor();
    if (index === 3)
      await (
        empty
          ? page.getByText("Your saved answers will appear here", {
              exact: true,
            })
          : button("Reopen Show gold scheme")
      ).waitFor();
    if (index === 4)
      await page
        .getByText(empty ? "Prepare a visit note" : "Fictional QA visit", {
          exact: true,
        })
        .waitFor();
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
      name + " overflows horizontally.",
    );
    await button(index === 4 ? "Finish tour" : "Next").waitFor();
    if (index > 0) await button("Back").waitFor();
    if (capture && screenshots) {
      await page.evaluate(async () => {
        await document.fonts.ready;
        await new Promise(requestAnimationFrame);
      });
      await page.screenshot({
        path: join(
          screenshots,
          size +
            "-" +
            (index + 1) +
            "-" +
            name.toLowerCase().replace(" ", "-") +
            ".png",
        ),
      });
    }
  }

  async function navigation(name) {
    if (
      page.viewportSize().width < 700 &&
      !["Overview", "Documents", "Transactions"].includes(name)
    ) {
      await button("More").click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name, exact: true })
        .click();
    } else {
      await button(name).click();
    }
  }

  try {
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      const path = new URL(request.url()).pathname;
      if (
        ["/api/action", "/api/upload"].includes(path) &&
        request.method() === "POST"
      )
        writes.push(path);
    });
    if (empty) await simulateGoogle(page, preview);
    await page.goto(preview.href);
    let session;
    if (empty) {
      const login = page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/api/session/google",
      );
      await button("Continue with Google").click();
      session = await (await login).json();
    } else {
      session = await exploreDemo(page);
    }
    auth = { Authorization: "Bearer " + session.token };
    if (!empty) {
      for (const action of [
        {
          type: "ask",
          question: "Show gold scheme",
          language: "en",
          requestId: "tour-browser-seed",
        },
        {
          type: "saveNote",
          title: "Fictional QA visit",
          text: "Ask for a copy of the July repair receipt.",
          status: "open",
        },
      ]) {
        const seeded = await page.request.post(url("action"), {
          headers: auth,
          data: action,
        });
        assert.equal(seeded.status(), 200);
      }
    }
    await openListedWorkspace(page, empty ? signedName : sampleName);
    original = await state();
    if (empty) {
      await button("Add your first document").waitFor();
      if (screenshots) {
        for (const [name, size] of [
          ["desktop", desktop],
          ["phone", phone],
        ]) {
          await page.setViewportSize(size);
          await page.evaluate(async () => {
            await document.fonts.ready;
            await new Promise(requestAnimationFrame);
          });
          await page.screenshot({
            path: join(screenshots, name + "-empty-family-overview.png"),
          });
        }
      }
    }
    // The overview has a direct launch entry even on phones where the sidebar is hidden.
    await button("Start case tour").click();
    await assertStep(0, true);
    for (let step = 1; step < pages.length; step++) {
      await button("Next").click();
      await assertStep(step, true);
      if (step === 2) {
        await button("Back").click();
        await assertStep(1);
        await button("Next").click();
        await assertStep(2);
        await page.setViewportSize(viewport === desktop ? phone : desktop);
        await assertStep(2);
        await page.setViewportSize(viewport);
        await assertStep(2);
      }
    }
    await button("Finish tour").click();
    await page.getByTestId("question-composer").waitFor();
    await button("Skip tour").waitFor({ state: "hidden" });

    await navigation("Documents");
    await navigation("Case tour"); // sidebar on desktop and More menu on phone
    await assertStep(0);
    await button("Next").click();
    await assertStep(1);
    await button("Next").click();
    await assertStep(2);
    await button("Skip tour").click();
    await button("Choose a file").waitFor();
    await button("Skip tour").waitFor({ state: "hidden" });

    await navigation("Case settings");
    const caseName = page.getByRole("textbox", {
      name: "Case name",
      exact: true,
    });
    const owner = page.getByLabel("Whose PAN is this?", { exact: true });
    const pan = page.getByLabel("Optional PAN", { exact: true });
    await caseName.fill("Unsaved case title");
    await owner.fill("Fictional record holder");
    await pan.fill("ABCDE0000A");
    await button("Replay the case tour").click();
    await assertStep(0);
    await button("Skip tour").click();
    await pan.waitFor();
    assert.equal(await pan.inputValue(), "ABCDE0000A");
    assert.equal(await owner.inputValue(), "Fictional record holder");
    assert.equal(await caseName.inputValue(), "Unsaved case title");
    assert.deepEqual(writes, [], "Visiting the tour issued a write request.");
    assert.deepEqual(
      records(await state()),
      records(original),
      "Tour changed the family records.",
    );
    if (empty) {
      assert.equal(await button("Log out of Tavomi").count(), 0);
      assert.equal(await button("Log out").count(), 0);
      await button("More").click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Log out", exact: true })
        .click();
      await page.getByTestId("welcome-screen").waitFor();
      assert.equal(await pan.count(), 0);
      await page.reload();
      await page.getByTestId("welcome-screen").waitFor();
      assert.equal(await page.getByTestId("workspace-picker").count(), 0);
      const revoked = await page.request.get(url("state"), { headers: auth });
      assert.equal(revoked.status(), 401);
    }
    assert.deepEqual(errors, []);
    console.log(
      "PASS",
      size,
      empty ? "simulated empty case" : "populated fictional case",
      "— five real pages, Back/Next, responsive resize, finish, replay, two skip origins and unchanged records.",
    );
  } finally {
    await page.close();
  }
}

(async () => {
  if (screenshots) await mkdir(screenshots, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_EXECUTABLE
      ? { executablePath: process.env.CHROME_EXECUTABLE }
      : {}),
  });
  try {
    await runCase(browser, desktop, false);
    await runCase(browser, phone, true);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
