// Run from Tavomi with its local preview and API running.
const assert = require("node:assert/strict");
const { mkdir } = require("node:fs/promises");
const { join } = require("node:path");
const { chromium } = require("playwright");
const {
  button,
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
const screenshots = process.env.TAVOMI_WORKSPACE_SCREENSHOTS;
const workspace = "Family statements";
const file = {
  name: "Fictional family statement.csv",
  mimeType: "text/csv",
  buffer: Buffer.from(
    [
      "Date,Description,Debit,Credit,Reference",
      "2024-05-05,Meera Jewellers,2000.00,,DEMO-MAY",
      "2024-06-05,Meera Jewellers,2000.00,,DEMO-JUN",
      "2024-07-05,Meera Jewellers,2000.00,,DEMO-JUL",
    ].join("\n"),
  ),
};

async function checkWidth(page, phase) {
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - innerWidth,
  );
  assert.equal(extra, 0, phase + " overflows horizontally.");
}

async function capture(page, name, region = page) {
  if (!screenshots) return;
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all(
      [...document.images]
        .filter((i) => i.currentSrc && i.getBoundingClientRect().width)
        .map((i) => i.decode()),
    );
    await new Promise(requestAnimationFrame);
  });
  await region.screenshot({ path: join(screenshots, name + ".png") });
}

async function visibleControl(page, scope, label) {
  const control = button(scope, label);
  await control.waitFor();
  await control.getByText(label, { exact: true }).waitFor();
  const bounds = await control.boundingBox();
  const { width, height } = page.viewportSize();
  assert.ok(
    bounds &&
      bounds.x >= 0 &&
      bounds.y >= 0 &&
      bounds.x + bounds.width <= width + 1 &&
      bounds.y + bounds.height <= height + 1,
    label + " must fit in the viewport at " + width + "px.",
  );
  const unobscured = await control.evaluate((el) => {
    const box = el.getBoundingClientRect();
    return el.contains(
      document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2),
    );
  });
  assert.equal(unobscured, true, label + " is obscured by another control.");
  return control;
}

async function assertMenuClosed(page) {
  for (const label of ["Log out", "Log out of Tavomi", "Leave demo"]) {
    assert.equal(
      await button(page, label).count(),
      0,
      label + " must only appear inside More.",
    );
  }
}

async function assertMore(page, shell = false) {
  await assertMenuClosed(page);
  const more = await visibleControl(page, page, "More");
  if (shell) {
    const bounds = await more.boundingBox();
    const { width, height } = page.viewportSize();
    if (width < 700)
      assert.ok(
        bounds.y >= height - 120,
        "More should be in the phone's bottom navigation.",
      );
    else
      assert.ok(
        bounds.x + bounds.width <= 310,
        "More should be in the desktop sidebar.",
      );
  }
  return more;
}

async function logoutInMore(page, label, shell = false) {
  await (await assertMore(page, shell)).click();
  const menu = page.getByRole("dialog");
  await menu.getByRole("heading", { name: "More", exact: true }).waitFor();
  assert.equal(
    await button(page, label === "Log out" ? "Leave demo" : "Log out").count(),
    0,
  );
  assert.equal(await button(page, label).count(), 1);
  await button(menu, label).scrollIntoViewIfNeeded();
  return visibleControl(page, menu, label);
}

async function checkSignedLogout(browser, viewport) {
  const context = await browser.newContext({
    viewport,
    reducedMotion: "reduce",
  });
  context.setDefaultTimeout(10000);
  try {
    const page = await context.newPage();
    await simulateGoogle(page, preview);
    await page.goto(preview.href);
    async function signIn() {
      const login = page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/api/session/google",
      );
      await button(page, "Continue with Google").click();
      const session = await (await login).json();
      await page.getByTestId("workspace-picker").waitFor();
      return { Authorization: "Bearer " + session.token };
    }
    async function leave(control, auth) {
      const signout = page.waitForResponse(
        (r) =>
          new URL(r.url()).pathname === "/api/session/logout" &&
          r.request().method() === "POST",
      );
      await control.click();
      assert.equal((await signout).status(), 200);
      await page.getByTestId("welcome-screen").waitFor();
      const rejected = await page.request.get(
        new URL("/api/state", preview).href,
        { headers: auth },
      );
      assert.equal(
        rejected.status(),
        401,
        "Online logout must revoke the previous server session.",
      );
    }
    const first = await signIn();
    await logoutInMore(page, "Log out");
    await button(page.getByRole("dialog"), "Close dialog").click();
    await assertMenuClosed(page);
    await leave(await logoutInMore(page, "Log out"), first);
    const auth = await signIn();
    const title = "Fictional branch visit";
    const note = await page.request.post(new URL("/api/action", preview).href, {
      headers: auth,
      data: {
        type: "saveNote",
        title,
        text: "Bring the fictional receipt.",
        status: "open",
      },
    });
    assert.equal(note.status(), 200);
    await openListedWorkspace(page, signedName);
    await assertMore(page, true);
    assert.equal(await button(page, "Leave demo").count(), 0);
    if (viewport.width < 700) {
      await page.setViewportSize({ width: 320, height: 640 });
      await checkWidth(page, "Signed-in 320px overview");
      await assertMore(page, true);
      await assertHeaderTarget(page, "Start case tour");
      await assertHeaderTarget(page, "Open case settings");
    }
    const other = await context.newPage();
    await simulateGoogle(other, preview);
    await other.goto(preview.href);
    await openListedWorkspace(other, signedName);
    if (viewport.width < 700) await button(other, "More").click();
    await button(other, "Visit notes").click();
    const privateNote = other.getByText(title, { exact: true });
    await privateNote.waitFor();
    await button(page, "Documents").click();
    await button(page, "New folder").waitFor();
    await logoutInMore(page, "Log out", true);
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    await button(page, "New folder").waitFor();
    await assertMenuClosed(page);
    await leave(await logoutInMore(page, "Log out", true), auth);
    await other.getByTestId("welcome-screen").waitFor({ timeout: 5000 });
    assert.equal(await privateNote.count(), 0);
    await Promise.all([page.reload(), other.reload()]);
    for (const tab of [page, other]) {
      await tab.getByTestId("welcome-screen").waitFor();
      assert.equal(await tab.getByTestId("workspace-picker").count(), 0);
    }
    console.log(
      "PASS",
      viewport.width +
        "px signed-in picker and workspace logout, server revocation and cross-tab clearing.",
    );
  } finally {
    await context.close();
  }
}

async function assertHeaderTarget(page, name) {
  const target = button(page, name);
  assert.ok(
    await target.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return (
        r.left >= 0 &&
        r.right <= innerWidth + 1 &&
        el.contains(
          document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2),
        )
      );
    }),
    name + " must remain visible at 320px.",
  );
}

async function checkLogoutWithOpenReader(page, offline) {
  const secondTab = await page.context().newPage();
  try {
    await secondTab.goto(preview.href);
    await openListedWorkspace(secondTab, workspace);
    await button(secondTab, "Documents").click();
    await button(secondTab, "Open folder Visit copies").click();
    await button(secondTab, "Inspect " + file.name).click();
    const reader = secondTab.getByTestId("document-preview");
    const privateCell = reader.getByText("DEMO-JUL", { exact: true });
    await privateCell.waitFor();
    const logoutPath = "/api/session/logout";
    if (offline) {
      await page.route("**" + logoutPath, (route) =>
        route.abort("internetdisconnected"),
      );
    }
    const logout = offline
      ? page.waitForEvent("requestfailed", {
          predicate: (r) => new URL(r.url()).pathname === logoutPath,
        })
      : page.waitForResponse((r) => new URL(r.url()).pathname === logoutPath);
    await (await logoutInMore(page, "Leave demo", true)).click();
    const result = await logout;
    if (offline)
      assert.match(result.failure().errorText, /INTERNET_DISCONNECTED/);
    else assert.equal(result.status(), 200);
    await page.getByTestId("welcome-screen").waitFor();
    // The second tab stays open and untouched while the first tab signs out.
    await secondTab.getByTestId("welcome-screen").waitFor({ timeout: 5000 });
    assert.equal(await reader.count(), 0);
    assert.equal(
      await secondTab.getByText("DEMO-JUL", { exact: true }).count(),
      0,
    );
    await Promise.all([page.reload(), secondTab.reload()]);
    for (const tab of [page, secondTab]) {
      await tab.getByTestId("welcome-screen").waitFor();
      assert.equal(await tab.getByTestId("workspace-picker").count(), 0);
    }
  } finally {
    await secondTab.close();
  }
}

async function runCase(browser, viewport, phone) {
  const context = await browser.newContext({
    viewport,
    reducedMotion: "reduce",
    deviceScaleFactor: 1,
  });
  context.setDefaultTimeout(12000);
  const page = await context.newPage();
  const btn = (name) => button(page, name);
  const picker = page.getByTestId("workspace-picker");
  const inspect = btn("Inspect " + file.name);
  const errors = [],
    downloads = [],
    demoStarts = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("download", (item) => downloads.push(item.suggestedFilename()));
  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname === "/api/session/demo" &&
      request.method() === "POST"
    )
      demoStarts.push(true);
  });
  async function newFolder(name) {
    await btn("New folder").click();
    await page.getByRole("textbox", { name: "Folder name" }).fill(name);
    await btn("Create folder").click();
    await btn("Back to document library").waitFor();
    await page.getByText("This folder is empty", { exact: true }).waitFor();
  }
  async function state(token) {
    const response = await page.request.get(
      new URL("/api/state", preview).href,
      { headers: { Authorization: "Bearer " + token } },
    );
    assert.equal(response.status(), 200);
    return response.json();
  }
  try {
    await page.goto(preview.href);
    await page.getByTestId("welcome-screen").waitFor();
    assert.equal(await btn("Explore demo").isEnabled(), true);
    assert.equal(
      demoStarts.length,
      0,
      "Loading Welcome created a guest session.",
    );
    await checkWidth(page, "Welcome");
    if (phone) {
      await page.setViewportSize({ width: 320, height: 710 });
      await checkWidth(page, "320px Welcome");
      await page.setViewportSize(viewport);
    }
    if (!phone) await capture(page, "welcome");
    const session = await exploreDemo(page);
    assert.equal(demoStarts.length, 1);
    await logoutInMore(page, "Leave demo");
    await button(page.getByRole("dialog"), "Close dialog").click();
    await assertMenuClosed(page);
    await openListedWorkspace(page, sampleName);
    await page.getByText("Case overview", { exact: true }).waitFor();
    await btn("Chats, 0").waitFor();
    const jewellerRows = page.getByRole("button", {
      name: /^View Malligai Jewellers,/,
    });
    const linkedRow = jewellerRows.filter({
      has: page.getByTestId("document-match-badge"),
    });
    assert.ok(
      (await linkedRow.count()) > 0,
      "A receipt-backed payment should have a gold check.",
    );
    assert.ok(
      (await jewellerRows.count()) > (await linkedRow.count()),
      "An uncorroborated payment to the same merchant should have no gold check.",
    );
    await checkWidth(page, "Sample overview");
    if (phone) {
      await page.setViewportSize({ width: 320, height: 710 });
      for (const control of [
        btn("Start case tour"),
        btn("Switch workspace"),
        btn("Start voice input"),
        btn("Choose conversation language"),
        btn("Send question"),
        page.getByRole("textbox", {
          name: "Your question or editable voice transcript",
          exact: true,
        }),
      ]) {
        const bounds = await control.boundingBox();
        assert.ok(
          bounds && bounds.x >= 0 && bounds.x + bounds.width <= 321,
          "320px overview clips a control.",
        );
      }
      await checkWidth(page, "320px overview");
      await page.setViewportSize(viewport);
    }
    if (!phone) await capture(page, "desktop");
    const composer = page.getByTestId("question-composer");
    const input = composer.getByRole("textbox", {
      name: "Your question or editable voice transcript",
      exact: true,
    });
    const speak = composer.getByRole("button", {
      name: "Start voice input",
      exact: true,
    });
    const language = composer.getByRole("button", {
      name: "Choose conversation language",
      exact: true,
    });
    const send = composer.getByRole("button", {
      name: "Send question",
      exact: true,
    });
    await input.waitFor();
    assert.equal(await input.isEditable(), true);
    await speak
      // With or without a speech key, Chromium can take dictation.
      .getByText("Speak", { exact: true })
      .waitFor();
    await language.getByText("English", { exact: true }).waitFor();
    assert.equal(await send.isDisabled(), true);
    const controlsInInputBox = await input.evaluate((field) => {
      const hero = field.closest('[data-testid="question-composer"]');
      for (
        let box = field.parentElement;
        box && box !== hero;
        box = box.parentElement
      ) {
        if (parseFloat(getComputedStyle(box).borderTopWidth) > 0) {
          return [
            "Start voice input",
            "Choose conversation language",
            "Send question",
          ].every((label) => box.querySelector('[aria-label="' + label + '"]'));
        }
      }
      return false;
    });
    assert.ok(
      controlsInInputBox,
      "Speak, language and Send should sit inside the bordered input box.",
    );
    assert.equal(await btn("Type a question").count(), 0);
    await language.click();
    const languageDialog = page.getByRole("dialog");
    for (const name of [
      "English · English",
      "தமிழ் · Tamil",
      "हिन्दी · Hindi",
    ]) {
      await languageDialog.getByRole("button", { name, exact: true }).waitFor();
    }
    await languageDialog
      .getByRole("button", { name: "Close dialog", exact: true })
      .click();
    const lines = [
      "Show July jeweller payments.",
      "Separate repairs from scheme instalments.",
    ];
    if (phone) await input.fill(lines.join("\n"));
    else {
      await input.focus();
      await page.keyboard.type(lines[0]);
      await input.press("Shift+Enter");
      await page.keyboard.type(lines[1]);
    }
    assert.equal(await input.inputValue(), lines.join("\n"));
    assert.equal(await send.isEnabled(), true);
    if (!phone)
      await capture(
        page,
        "question-input",
        page.getByTestId("question-composer"),
      );
    await input.fill("");
    await btn("Switch workspace").click();
    await picker.waitFor();
    await checkWidth(page, "Picker");
    await page.getByRole("textbox", { name: "Workspace name" }).fill(workspace);
    await btn("Create workspace").click();
    await btn("Start voice input").waitFor();
    if (phone) await capture(page, "phone");
    await btn("Add your first document").click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Choose a fictional file" })
      .waitFor();
    await btn("Close dialog").click();
    const original = await state(session.token);
    assert.notEqual(original.caseId, session.state.caseId);
    for (const kind of [
      "documents",
      "transactions",
      "folders",
      "answers",
      "notes",
    ])
      assert.equal(original[kind].length, 0, kind + " should start empty.");
    await btn("Documents").click();
    await page
      .getByText("Your case has no documents yet", { exact: true })
      .waitFor();
    await newFolder("Visit copies");
    await btn("Back to document library").click();
    await newFolder("Bank statements");
    await btn("Choose a file").click();
    const chooser = page.waitForEvent("filechooser");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Choose a fictional file" })
      .click();
    const uploaded = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/upload",
    );
    await (await chooser).setFiles(file);
    assert.ok((await uploaded).ok(), "Fictional file upload failed.");
    await inspect.getByText(/Ready$/).waitFor({ timeout: 30000 });
    const afterUpload = await state(session.token);
    const source = afterUpload.folders.find(
      (f) => f.name === "Bank statements",
    );
    const destination = afterUpload.folders.find(
      (f) => f.name === "Visit copies",
    );
    assert.equal(afterUpload.documents.length, 1);
    assert.equal(
      afterUpload.transactions.filter(
        (row) => row.documentId === afterUpload.documents[0].id,
      ).length,
      3,
    );
    assert.equal(afterUpload.documents[0].folderId, source.id);
    const read = page.waitForResponse((r) =>
      new URL(r.url()).pathname.endsWith("/preview"),
    );
    await inspect.click();
    assert.ok((await read).ok());
    const reader = page.getByTestId("document-preview");
    await reader.getByText("DEMO-JUL", { exact: true }).waitFor();
    await reader.getByText("2024-05-05", { exact: true }).waitFor();
    assert.equal(await page.context().pages().length, 1);
    assert.deepEqual(downloads, []);
    await checkWidth(page, "Document reader");
    const close = btn("Close dialog");
    const position = await close.boundingBox();
    assert.ok(
      position &&
        position.x >= 0 &&
        position.x + position.width <= viewport.width + 1,
    );
    if (!phone) await capture(page, "document-reader");
    await close.click();
    await btn("Select files").click();
    await btn("Select " + file.name).click();
    await btn("Move files").click();
    await btn("Visit copies").click();
    await page.getByText("1 file moved.", { exact: true }).waitFor();
    await inspect.waitFor();
    await btn("Back to document library").click();
    await btn("Open folder Bank statements").click();
    await page.getByText("This folder is empty", { exact: true }).waitFor();
    assert.equal(await inspect.count(), 0);
    const folderUrl = page.url();
    assert.match(new URL(folderUrl).pathname, /\/documents\/folders\/[\w-]+$/);
    await page.reload();
    await page.getByText("This folder is empty", { exact: true }).waitFor();
    assert.equal(page.url(), folderUrl);
    await page.goBack();
    await btn("Open folder Bank statements").waitFor();
    await page.goForward();
    await page.getByText("This folder is empty", { exact: true }).waitFor();
    await btn("Switch workspace").click();
    await picker.waitFor();
    await btn("Open " + workspace).waitFor();
    if (!phone) await capture(page, "workspaces");
    await openListedWorkspace(page, workspace);
    const reopened = await state(session.token);
    assert.equal(reopened.caseId, original.caseId);
    assert.equal(reopened.documents[0].id, afterUpload.documents[0].id);
    assert.equal(reopened.documents[0].folderId, destination.id);
    await btn("Documents").click();
    await btn("Open folder Visit copies").click();
    await inspect.waitFor();
    await btn("Switch workspace").click();
    await openListedWorkspace(page, sampleName);
    const sample = await state(session.token);
    assert.ok(sample.documents.length);
    assert.ok(sample.documents.every((d) => d.id !== reopened.documents[0].id));
    await checkLogoutWithOpenReader(page, phone);
    if (phone) {
      // The offline browser dropped its token; revoke the synthetic server session as cleanup.
      const cleanup = await page.request.post(
        new URL("/api/session/logout", preview).href,
        {
          headers: { Authorization: "Bearer " + session.token },
          data: {},
        },
      );
      assert.equal(cleanup.status(), 200);
    }
    assert.equal(
      demoStarts.length,
      1,
      "Leaving a guest workspace silently created a new demo.",
    );
    assert.deepEqual(errors, []);
    console.log(
      "PASS",
      phone ? "390px phone" : "1440px desktop",
      "— intentional entry, separate workspace, folders, original preview, move, reopen,",
      phone
        ? "offline logout cleared both tabs."
        : "online logout cleared both tabs.",
    );
  } finally {
    await context.close();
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
    await runCase(browser, { width: 1440, height: 950 }, false);
    await runCase(browser, { width: 390, height: 844 }, true);
    for (const viewport of [
      { width: 1440, height: 950 },
      { width: 390, height: 844 },
    ]) {
      await checkSignedLogout(browser, viewport);
    }
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
