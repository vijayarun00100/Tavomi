// Browser-level image loading and fallback. All profiles and image responses are synthetic.
const assert = require("node:assert/strict");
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
const photos = "https://lh3.googleusercontent.com/a/tavomi-fictional-";
const name = "Priya Rao";
const initialPhoto = photos + "violet";
const missingPhoto = photos + "missing";
const nextPhoto = photos + "blue";
const recoveredPhoto = photos + "recovered";
const sameUrlPhoto = photos + "same-url";

async function loadedPhoto(chip, expected) {
  const photo = chip.getByTestId("account-photo");
  await photo.waitFor();
  // React Native Web paints its Image using a background with an img for intrinsic size.
  await photo.page().waitForFunction(
    ({ expected }) => {
      const root = document.querySelector('[data-testid="account-photo"]');
      if (!root) return false;
      return [root, ...root.querySelectorAll("*")].some((node) => {
        const bounds = node.getBoundingClientRect();
        if (!bounds.width || !bounds.height) return false;
        const css = getComputedStyle(node);
        return (
          css.opacity !== "0" &&
          (css.backgroundImage.includes(expected) ||
            (node instanceof HTMLImageElement &&
              node.currentSrc === expected &&
              node.complete &&
              node.naturalWidth > 0))
        );
      });
    },
    { expected },
  );
}

(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_EXECUTABLE
      ? { executablePath: process.env.CHROME_EXECUTABLE }
      : {}),
  });
  const page = await browser.newPage({
    viewport: { width: 390, height: 844 },
    reducedMotion: "reduce",
  });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.setDefaultTimeout(10000);
  let picture = initialPhoto;
  let sameUrlAvailable = false;
  const requests = [];
  const navigationRequests = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path === "/api/session/google" || path === "/api/cases/select")
      navigationRequests.push(path);
  });
  await page.route(photos + "*", async (route) => {
    const url = route.request().url();
    requests.push(url);
    if (url === missingPhoto || (url === sameUrlPhoto && !sameUrlAvailable))
      return route.fulfill({
        status: 404,
        headers: { "Cache-Control": "no-store" },
        body: "Fictional missing photo",
      });
    const color = url === initialPhoto ? "#8855cc" : "#3886dc";
    return route.fulfill({
      contentType: "image/svg+xml",
      headers: { "Cache-Control": "no-store" },
      body:
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="' +
        color +
        '"/></svg>',
    });
  });
  try {
    await simulateGoogle(page, preview, () => ({
      userName: name,
      userPicture: picture,
    }));
    await page.goto(preview.href);
    const login = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/session/google",
    );
    await button(page, "Continue with Google").click();
    const session = await (await login).json();
    await openListedWorkspace(page, signedName);
    const chip = button(page, "Open case settings");
    await loadedPhoto(chip, initialPhoto);
    await chip.click();
    async function changeSavedProfile(url, caseName) {
      picture = url;
      await page
        .getByRole("textbox", { name: "Case name", exact: true })
        .fill(caseName);
      const updated = page.waitForResponse(
        (r) =>
          new URL(r.url()).pathname === "/api/action" &&
          r.request().postDataJSON()?.type === "caseName",
      );
      await button(page, "Save case name").click();
      assert.equal((await updated).status(), 200);
    }
    const imageFailure = page.waitForResponse((r) => r.url() === missingPhoto);
    await changeSavedProfile(missingPhoto, "Fictional visit records");
    assert.equal((await imageFailure).status(), 404);
    await chip.getByTestId("account-photo").waitFor({ state: "detached" });
    await chip.getByText("PR", { exact: true }).waitFor();
    await changeSavedProfile(nextPhoto, "Fictional visit receipts");
    await loadedPhoto(chip, nextPhoto);
    assert.ok(requests.includes(nextPhoto));
    await changeSavedProfile(null, "Fictional family receipts");
    await chip.getByTestId("account-photo").waitFor({ state: "detached" });
    await chip.getByText("PR", { exact: true }).waitFor();
    assert.equal(await chip.getByTestId("account-photo").count(), 0);
    const returningName = "Fictional family receipts";
    await page.reload();
    const reopened = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/cases/select",
    );
    await openListedWorkspace(page, returningName);
    const activeCase = await (await reopened).json();
    assert.equal(activeCase.caseId, session.state.caseId);
    assert.equal(activeCase.userId, session.state.userId);
    await chip.click();
    const caseNameField = page.getByRole("textbox", {
      name: "Case name",
      exact: true,
    });
    assert.equal(await caseNameField.inputValue(), returningName);
    const unsaved = "Unsaved fictional case name";
    await caseNameField.fill(unsaved);
    const beforeRefresh = [...navigationRequests];
    const refreshPath = "/api/session/google/photo";
    const failure = "Choose the same Google account to refresh this photo.";
    let refreshCount = 0;
    await page.route("**" + refreshPath, async (route) => {
      const request = route.request();
      assert.equal(request.method(), "POST");
      assert.ok(
        request.headers().authorization === "Bearer " + session.token,
        "Refresh must use the original local session.",
      );
      assert.ok(
        request.postDataJSON().idToken === "fictional-browser-credential",
        "Refresh must forward the synthetic Google credential.",
      );
      refreshCount++;
      if (refreshCount === 1)
        return route.fulfill({ status: 403, json: { detail: failure } });
      if (picture === sameUrlPhoto) sameUrlAvailable = true;
      else picture = recoveredPhoto;
      await route.fulfill({ json: { userPicture: picture } });
    });

    const refresh = button(page, "Refresh Google photo");
    const dialog = page.getByRole("dialog");
    const provider = dialog.getByRole("button", {
      name: "Continue with Google",
      exact: true,
    });
    await refresh.click();
    await provider.waitFor();
    await dialog
      .getByRole("button", { name: "Close dialog", exact: true })
      .click();
    await dialog.waitFor({ state: "hidden" });
    assert.equal(
      refreshCount,
      0,
      "Closing the prompt should leave the profile untouched.",
    );
    await refresh.click();
    const rejected = page.waitForResponse(
      (r) => new URL(r.url()).pathname === refreshPath,
    );
    await provider.click();
    assert.equal((await rejected).status(), 403);
    await dialog.getByText(failure, { exact: true }).waitFor();
    await provider.waitFor();
    assert.equal(await page.getByTestId("account-photo").count(), 0);
    const accepted = page.waitForResponse(
      (r) => new URL(r.url()).pathname === refreshPath,
    );
    await provider.click();
    assert.equal((await accepted).status(), 200);
    await dialog.waitFor({ state: "hidden" });
    await loadedPhoto(chip, recoveredPhoto);
    assert.equal(
      await caseNameField.inputValue(),
      unsaved,
      "Refreshing must preserve open Settings and its draft.",
    );
    assert.deepEqual(
      navigationRequests,
      beforeRefresh,
      "Refreshing must not start a new sign-in or switch workspaces.",
    );
    assert.equal(refreshCount, 2);
    await page.reload();
    const restored = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/cases/select",
    );
    await openListedWorkspace(page, returningName);
    const returned = await (await restored).json();
    assert.equal(returned.caseId, activeCase.caseId);
    assert.equal(returned.userId, activeCase.userId);
    await loadedPhoto(chip, recoveredPhoto);
    await chip.click();
    assert.equal(await caseNameField.inputValue(), returningName);

    const unavailable = page.waitForResponse((r) => r.url() === sameUrlPhoto);
    await changeSavedProfile(sameUrlPhoto, "Fictional receipt copies");
    assert.equal((await unavailable).status(), 404);
    await chip.getByTestId("account-photo").waitFor({ state: "detached" });
    await chip.getByText("PR", { exact: true }).waitFor();
    const previousAvatar = await chip.elementHandle();
    const navigationBeforeRetry = [...navigationRequests];
    await refresh.click();
    const sameUrlRefresh = page.waitForResponse(
      (r) => new URL(r.url()).pathname === refreshPath,
    );
    const reloadedImage = page.waitForResponse(
      (r) => r.url() === sameUrlPhoto && r.status() === 200,
    );
    await provider.click();
    assert.equal(
      (await (await sameUrlRefresh).json()).userPicture,
      sameUrlPhoto,
    );
    await reloadedImage;
    await dialog.waitFor({ state: "hidden" });
    await loadedPhoto(chip, sameUrlPhoto);
    assert.equal(
      await previousAvatar.evaluate((el) => el.isConnected),
      false,
      "The failed avatar should remount when the refreshed URL is unchanged.",
    );
    await previousAvatar.dispose();
    assert.deepEqual(navigationRequests, navigationBeforeRetry);
    assert.equal(await caseNameField.inputValue(), "Fictional receipt copies");
    assert.equal(await button(page, "Log out of Tavomi").count(), 0);
    assert.equal(await button(page, "Log out").count(), 0);
    await button(page, "More").click();
    await button(page.getByRole("dialog"), "Log out").click();
    await page.getByTestId("welcome-screen").waitFor();
    await page.unroute("**/api/cases"); // Restore the real demo picker, including its sample workspace.
    await exploreDemo(page);
    // Even a malformed demo payload carrying a photo must leave the demo avatar as initials.
    await page.route("**/api/cases/select", async (route) => {
      const response = await route.fetch();
      const state = await response.json();
      await route.fulfill({
        response,
        json: {
          ...state,
          isDemo: true,
          userName: name,
          userPicture: photos + "demo",
        },
      });
    });
    await openListedWorkspace(page, sampleName);
    await chip.getByText("PR", { exact: true }).waitFor();
    assert.equal(await chip.getByTestId("account-photo").count(), 0);
    assert.equal(requests.includes(photos + "demo"), false);
    await chip.click();
    await caseNameField.waitFor();
    assert.equal(
      await refresh.count(),
      0,
      "Guest Settings must not offer Google photo refresh.",
    );
    assert.equal(refreshCount, 3);
    assert.deepEqual(errors, []);
    console.log(
      "PASS mobile Chromium — profile image replacement, initials, returning-workspace photo recovery, cancellation, rejected account, same-session retry, recovery at an unchanged photo URL and guest exclusion.",
    );
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
