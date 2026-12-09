import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFileSync, writeFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { createHash } from "node:crypto";
import { createServer } from "node:net";

const catalog = JSON.parse(readFileSync(new URL("../catalog.json", import.meta.url)));
const exact = "B071FMSY5S";
const secondExact = "B07HZ4NFSL";
const tooWide = "B071ZLY1BR";
const itemLink = (id) => `#product-${id}`;

async function freePort() {
  const socket = createServer();
  socket.listen(0, "127.0.0.1");
  await once(socket, "listening");
  const { port } = socket.address();
  await new Promise((resolve) => socket.close(resolve));
  return port;
}

async function ownServer(testInfo) {
  const db = testInfo.outputPath("responses.sqlite");
  const port = await freePort();
  let child;
  let log = "";
  const url = `http://127.0.0.1:${port}`;
  return {
    db, url,
    async start() {
      child = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", port], {
        env: { ...process.env, UI_TEST_MODE: "1", UI_STUDY_DB: db, NEXT_TELEMETRY_DISABLED: "1" },
        stdio: ["ignore", "pipe", "pipe"],
      });
      for (const stream of [child.stdout, child.stderr]) stream.on("data", (data) => { log += data; });
      await expect.poll(async () => (await fetch(url).catch(() => null))?.status, { timeout: 8_000 }).toBe(200);
      return child.pid;
    },
    async stop() {
      if (child && child.exitCode === null && child.signalCode === null) {
        const closed = once(child, "exit");
        child.kill("SIGTERM");
        await closed;
      }
      writeFileSync(testInfo.outputPath("server.log"), log);
    },
  };
}

const study = test.extend({
  server: async ({}, use, testInfo) => {
    const server = await ownServer(testInfo);
    try {
      await server.start();
      await use(server);
    } finally {
      await server.stop();
    }
  },
});

async function selectProduct(page, id) {
  await page.locator(itemLink(id)).click();
  await page.getByRole("button", { name: "Choose this item" }).click();
  await expect(page.getByRole("button", { name: "Task completed" })).toBeVisible();
}

function snapshot(path) {
  const db = new DatabaseSync(path, { readOnly: true });
  try {
    return {
      tasks: db.prepare("SELECT run, source, view, product FROM completions ORDER BY view").all(),
      votes: db.prepare("SELECT run, source, choice FROM ballots ORDER BY choice").all(),
    };
  } finally {
    db.close();
  }
}

for (const viewport of [{ width: 1440, height: 1060 }, { width: 390, height: 844 }]) {
  study(`epoch 1 · real navigation and task at ${viewport.width}px`, async ({ page, server }, testInfo) => {
    await page.setViewportSize(viewport);
    await page.goto(server.url);
    const layouts = [];
    for (const [index, name] of ["Layout A", "Layout B"].entries()) {
      await page.getByRole("link", { name, exact: true }).click();
      await expect(page.getByRole("heading", { name: "6 results" })).toBeVisible();
      const list = page.locator("ul[data-layout]");
      const shape = await list.getAttribute("data-layout");
      layouts.push(shape);
      const ids = await list.locator(".product").evaluateAll((links) => links.map((link) => link.id.slice(8)));
      expect(ids).toEqual(catalog.products.map((product) => product.id));
      const photos = list.getByRole("img");
      await expect(photos).toHaveCount(6);
      for (const product of catalog.products) {
        await expect.poll(() => photos.nth(ids.indexOf(product.id)).evaluate((image) => image.naturalWidth)).toBeGreaterThan(0);
        const bytes = await (await page.request.get(server.url + product.photo)).body();
        expect(createHash("sha256").update(bytes).digest("hex")).toBe(product.photoSha256);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
      await page.screenshot({ path: testInfo.outputPath(`${shape}.png`), fullPage: true });

      await page.getByRole("searchbox").fill("blue");
      await page.getByRole("searchbox").press("Enter");
      await expect(page.getByRole("heading", { name: "5 results" })).toBeVisible();
      await page.locator(itemLink(exact)).focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("heading", { name: "Revolve Loveseat" })).toBeFocused();
      if (viewport.width === 390) await page.getByRole("button", { name: "Back to results" }).click();
      else await page.keyboard.press("Escape");
      await expect(page.locator(itemLink(exact))).toBeFocused();
      await page.goBack();
      await expect(page.getByRole("heading", { name: "6 results" })).toBeVisible();
      await selectProduct(page, index === 0 ? exact : secondExact);
      await page.getByRole("button", { name: "Back to results" }).click();
    }
    expect(layouts.toSorted()).toEqual(["rows", "tiles"]);
    await expect(page.getByRole("button", { name: "Save preference" })).toBeDisabled();
    expect(snapshot(server.db).tasks).toHaveLength(2);
    expect(snapshot(server.db).votes).toHaveLength(0);
  });
}

study("epoch 2 · premature, invalid and concurrent ballots", async ({ page, browser, server }, testInfo) => {
  await page.goto(server.url);
  await expect(page.locator("ul[data-layout]")).toBeVisible();
  const post = (action, view, value) => page.request.post(server.url + "/api/study", {
    data: { action, run: catalog.runId, view, ...(action === "vote" ? { choice: value } : { product: value }) },
  });
  expect((await post("vote", "first", "first")).status()).toBe(409);
  expect((await post("complete", "first", tooWide)).status()).toBe(422);
  expect((await post("complete", "first", "missing")).status()).toBe(400);

  let release;
  const wait = new Promise((resolve) => { release = resolve; });
  let committed;
  const responseReady = new Promise((resolve) => { committed = resolve; });
  await page.route("**/api/study", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    const response = await route.fetch();
    committed();
    await wait;
    await route.fulfill({ response });
  });
  try {
    await page.locator(itemLink(exact)).click();
    await page.getByRole("button", { name: "Choose this item" }).click();
    await responseReady;
    await page.getByRole("link", { name: "Layout B", exact: true }).click();
    await expect(page.getByRole("heading", { name: "6 results" })).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByRole("heading", { name: "Which layout helped you choose?" })).toBeVisible();
  expect((await post("vote", "second", "first")).status()).toBe(409);
  expect((await post("complete", "second", secondExact)).status()).toBe(200);
  const results = await Promise.all([
    post("vote", "second", "first"), post("vote", "second", "second"),
  ]);
  expect(results.map((response) => response.status()).toSorted()).toEqual([200, 409]);
  const saved = await results.find((response) => response.ok()).json();
  expect((await post("vote", "second", saved.ballot)).status()).toBe(200);

  const untouched = await browser.newContext();
  try {
    const response = await untouched.request.get(server.url + "/api/study");
    expect(await response.json()).toMatchObject({ ballot: null, completions: {} });
  } finally {
    await untouched.close();
  }
  const state = snapshot(server.db);
  expect(state.votes).toEqual([{ run: catalog.runId, source: "automated", choice: saved.ballot }]);
  expect(state.tasks).toHaveLength(2);
  writeFileSync(testInfo.outputPath("observed.json"), JSON.stringify(state, null, 2));
});

study("epoch 2 · simultaneous first tabs share one session", async ({ context, server }) => {
  const page = await context.newPage();
  const other = await context.newPage();
  let initRequests = 0;
  let release;
  const firstReady = new Promise((resolve) => { release = resolve; });
  let incoming;
  const hold = new Promise((resolve) => { incoming = resolve; });
  await context.route("**/api/study?view=first", async (route) => {
    initRequests++;
    if (initRequests === 1) {
      const initial = await route.fetch();
      incoming();
      await firstReady;
      await route.fulfill({ response: initial });
    } else {
      await route.continue();
    }
  });
  try {
    await page.goto(server.url);
    await hold;
    await other.goto(server.url + "?view=second");
    await expect(other.getByText("Loading products…")).toBeVisible();
    expect(initRequests).toBe(1);
  } finally {
    release();
  }
  await expect(other.getByRole("heading", { name: "6 results" })).toBeVisible();
  await selectProduct(page, exact);
  await selectProduct(other, secondExact);
  await expect(other.getByRole("radio", { name: "Layout B" })).toBeVisible();
  const persisted = snapshot(server.db);
  expect(persisted.tasks.map(({ product }) => product)).toEqual([exact, secondExact]);
});

test("epoch 3 · fresh process and browser replay", async ({ browser }, testInfo) => {
  const server = await ownServer(testInfo);
  try {
    const before = await server.start();
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(server.url);
    await expect(page.locator("ul[data-layout]")).toBeVisible();
    const initial = await (await page.request.get(server.url + "/api/study")).json();
    expect(Object.keys(initial).sort()).toEqual(["ballot", "completions", "shape"]);
    await selectProduct(page, exact);
    await page.getByRole("link", { name: "Layout B", exact: true }).click();
    await selectProduct(page, secondExact);
    const deepLink = page.url();
    await page.getByRole("radio", { name: "Layout B" }).check();
    await page.getByRole("button", { name: "Save preference" }).click();
    await expect(page.getByText("Preference saved · Layout B")).toBeVisible();
    const browserState = await context.storageState();
    await context.close();
    await server.stop();
    const after = await server.start();
    expect(after).not.toBe(before);
    const reopened = await browser.newContext({ storageState: browserState });
    try {
      const freshPage = await reopened.newPage();
      await freshPage.goto(deepLink);
      await expect(freshPage.getByRole("heading", { name: "Blaine Loveseat" })).toBeVisible();
      await expect(freshPage.getByText("Preference saved · Layout B")).toBeVisible();
      await expect(freshPage.getByText("Saved Blaine Loveseat for Layout B.")).toBeVisible();
      const state = snapshot(server.db);
      expect(state.tasks.map(({ product }) => product)).toEqual([exact, secondExact]);
      expect(state.votes).toEqual([{ run: catalog.runId, source: "automated", choice: "second" }]);
      writeFileSync(testInfo.outputPath("observed.json"), JSON.stringify({ before, after, deepLink, ...state }, null, 2));
    } finally {
      await reopened.close();
    }
  } finally {
    await server.stop();
  }
});

study("epoch 3 · held-out direct link and empty search at 320px", async ({ page, server }) => {
  await page.setViewportSize({ width: 320, height: 650 });
  await page.goto(server.url + `?run=${catalog.runId}&view=second&item=${secondExact}`);
  await expect(page.getByRole("heading", { name: "Blaine Loveseat" })).toBeFocused();
  await page.getByRole("button", { name: "Back to results" }).click();
  await expect(page.getByRole("heading", { name: "6 results" })).toBeVisible();
  await page.getByRole("searchbox").fill("green chaise");
  await page.getByRole("searchbox").press("Enter");
  await expect(page.getByRole("heading", { name: "0 results" })).toBeVisible();
  await page.getByRole("button", { name: "Clear search" }).click();
  await expect(page.getByRole("heading", { name: "6 results" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
});
