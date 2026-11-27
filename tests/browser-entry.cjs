const assert = require("node:assert/strict");

const sampleName = "Appa’s financial records";
const signedName = "Fictional family workspace";

function button(page, name) {
  return page.getByRole("button", { name, exact: true });
}

async function openListedWorkspace(page, name) {
  await page.getByTestId("workspace-picker").waitFor();
  await button(page, "Open " + name).click();
  await button(page, "Start voice input").waitFor();
}

async function exploreDemo(page) {
  await page.getByTestId("welcome-screen").waitFor();
  const response = page.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/session/demo",
  );
  await button(page, "Explore demo").click();
  const session = await response;
  assert.equal(session.status(), 200);
  await page.getByTestId("workspace-picker").waitFor();
  return session.json();
}

// Exercise the web credential callback without contacting Google. The local API
// backs the fictional records and logout. The browser sees a signed-in identity.
async function simulateGoogle(page, preview, profile = () => ({})) {
  await page.route("https://accounts.google.com/**", (route) => route.abort());
  await page.addInitScript(() => {
    let callback;
    window.google = {
      accounts: {
        id: {
          initialize(settings) {
            callback = settings.callback;
          },
          renderButton(host) {
            const entry = document.createElement("button");
            entry.textContent = "Continue with Google";
            entry.onclick = () =>
              callback({ credential: "fictional-browser-credential" });
            host.replaceChildren(entry);
          },
        },
      },
    };
  });
  await page.route("**/api/features", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        google: true,
        googleClientId: "fictional-browser-client",
      },
    });
  });
  await page.route("**/api/session/google", async (route) => {
    assert.equal(
      route.request().postDataJSON().idToken,
      "fictional-browser-credential",
    );
    const response = await page.request.post(
      new URL("/api/session/demo", preview).href,
      { data: {} },
    );
    assert.equal(response.status(), 200);
    const session = await response.json();
    const created = await page.request.post(
      new URL("/api/cases/create", preview).href,
      {
        headers: { Authorization: "Bearer " + session.token },
        data: { name: signedName },
      },
    );
    assert.equal(created.status(), 200);
    const state = { ...(await created.json()), isDemo: false, ...profile() };
    await route.fulfill({ json: { token: session.token, state } });
  });
  await page.route("**/api/cases", async (route) => {
    const response = await route.fetch();
    const cases = await response.json();
    await route.fulfill({
      response,
      json: cases.filter((item) => !item.isSampleCase),
    });
  });
  for (const endpoint of ["state", "cases/select", "action"]) {
    await page.route("**/api/" + endpoint, async (route) => {
      const response = await route.fetch();
      if (!response.ok()) return route.fulfill({ response });
      await route.fulfill({
        response,
        json: { ...(await response.json()), isDemo: false, ...profile() },
      });
    });
  }
}

module.exports = {
  button,
  exploreDemo,
  openListedWorkspace,
  sampleName,
  signedName,
  simulateGoogle,
};
