// Run with Playwright against a local Tavomi web build. Never initiates sign-in.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { button } = require("./browser-entry.cjs");

async function run() {
  const url = new URL(process.argv[2] || "http://127.0.0.1:5173");
  assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROME_EXECUTABLE
      ? { executablePath: process.env.CHROME_EXECUTABLE }
      : {}),
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 390, height: 844 },
    });
    page.setDefaultTimeout(5000);
    let mode = "offline";
    let attempts = 0;
    const signInRequests = [];
    await page.route("**/api/features", (route) => {
      attempts++;
      if (mode === "offline") return route.abort("internetdisconnected");
      return route.fulfill({
        json: {
          google: mode === "enabled",
          googleClientId: mode === "enabled" ? "fictional-client-id" : "",
        },
      });
    });
    await page.route("https://accounts.google.com/**", (route) =>
      route.abort(),
    );
    page.on("request", (request) => {
      if (new URL(request.url()).pathname.startsWith("/api/session/"))
        signInRequests.push(request.method());
    });
    const retry = button(page, "Retry connection");
    const google = button(page, "Continue with Google");
    const unavailable = page.getByText(
      /Google sign-in is unavailable in this build/i,
    );

    await page.goto(url.href);
    await retry.waitFor();
    assert.equal(await google.isDisabled(), true);
    assert.equal(
      await unavailable.count(),
      0,
      "A connection error must not claim Google sign-in is unconfigured.",
    );
    assert.match(
      await page.getByRole("alert").innerText(),
      /connection|reach Tavomi/i,
    );
    const beforeRetry = attempts;
    mode = "enabled";
    await retry.click();
    await retry.waitFor({ state: "hidden" });
    assert.ok(
      attempts > beforeRetry,
      "Retry must fetch the configuration again.",
    );
    assert.equal(await google.isEnabled(), true);
    assert.equal(await unavailable.count(), 0);

    mode = "disabled";
    await page.reload();
    await unavailable.waitFor();
    assert.equal(await google.isDisabled(), true);
    assert.equal(await retry.count(), 0);
    assert.deepEqual(signInRequests, []);
    console.log(
      "PASS Welcome distinguishes connectivity from disabled Google sign-in and Retry restores the enabled action.",
    );
  } finally {
    await browser.close();
  }
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
