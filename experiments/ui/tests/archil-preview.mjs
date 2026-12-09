import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { chromium } from "@playwright/test";

if (process.argv.length !== 3 || process.argv[2] !== "--live") {
  console.log("Pass --live to create a metered sandbox on an existing Archil disk. See README.md for configuration.");
  process.exit(process.argv.length === 2 ? 0 : 2);
}

const { ARCHIL_API_KEY, ARCHIL_REGION, ARCHIL_DISK_ID } = process.env;
if (!ARCHIL_API_KEY || !ARCHIL_REGION || !ARCHIL_DISK_ID) {
  throw new Error("Set ARCHIL_API_KEY, ARCHIL_REGION and ARCHIL_DISK_ID before running a live preview.");
}
const modules = pathToFileURL(resolve(".archil-sdk/node_modules") + "/");
const { Archil } = await import(new URL("disk/dist/index.mjs", modules));
const { forwardPort } = await import(new URL("disk/dist/tunnel.mjs", modules));
const archil = new Archil({ apiKey: ARCHIL_API_KEY, region: ARCHIL_REGION });
const catalog = JSON.parse(await readFile("catalog.json", "utf8"));
const name = `sidework-ui-${randomUUID().slice(0, 8)}`;
const remote = `/mnt/shared/experiments/ui/${name}`;
const log = (phase, data = {}) => console.log(JSON.stringify({ phase, ...data }));
const disk = await archil.disks.get(ARCHIL_DISK_ID);
const archive = execFileSync("tar", ["-czf", "-", "app", "lib", "public", "catalog.json", "package.json", "package-lock.json"], {
  env: { ...process.env, COPYFILE_DISABLE: "1" },
});
assert.ok(archive.byteLength <= 128 * 1024);
log("input", { bytes: archive.length, sha256: createHash("sha256").update(archive).digest("hex") });

let sandbox, forward, browser;
async function closeForward() {
  await forward?.close();
  forward = undefined;
}
async function runChecked(command, timeoutSeconds = 25) {
  const result = await sandbox.exec(command, { cwd: "/opt/ui", timeoutSeconds });
  assert.equal(result.exitCode, 0, `${command} failed: ${result.stderr?.slice(-2400)}`);
  return result.stdout.trim();
}
async function startPreview() {
  const process = await sandbox.run("node node_modules/next/dist/bin/next start -H 0.0.0.0 -p 3000", {
    cwd: "/opt/ui", env: { UI_TEST_MODE: "1", UI_STUDY_DB: "/opt/ui/state/replay.sqlite", NEXT_TELEMETRY_DISABLED: "1" },
    timeoutSeconds: 300,
  });
  forward = await forwardPort(sandbox, 3000, { localPort: 0, onWarning: () => console.log("Tunnel warning") });
  assert.equal(new URL(forward.url).hostname, "127.0.0.1");
  for (let attempt = 0; attempt < 16; attempt++) {
    const response = await fetch(forward.url, { signal: AbortSignal.timeout(2500) }).catch(() => null);
    if (response?.ok && (await response.text()).includes("Room for a sofa")) return process.id;
    await delay(400);
  }
  throw new Error("Private preview did not become ready");
}

try {
  sandbox = await archil.sandboxes.create({
    name, baseImage: "node:24-bookworm", vcpuCount: 1, memSizeMib: 2048,
    maxTtlSeconds: 480, idleTtlSeconds: 180, maxConcurrentExecs: 4,
    mounts: [{ disk, path: "/mnt/shared", conditional: true }],
  });
  log("running", { status: sandbox.status, imageDigest: sandbox.imageDigest, platform: sandbox.platform });
  await sandbox.files.uploadFile(archive, "/opt/ui/source.tgz");
  await runChecked(
    "tar -xzf source.tgz && npm ci --ignore-scripts --no-audit --no-fund && NEXT_TELEMETRY_DISABLED=1 npm run build && node --version && du -sk /opt/ui",
    140,
  );
  log("built");
  const first = await startPreview();
  assert.deepEqual(await sandbox.listPorts(), []);
  const privatePort = await sandbox.createPortToken(3000, { ttl: "2m" });
  try {
    const unauthed = await fetch(`https://${privatePort.hostname}`, {
      redirect: "manual", signal: AbortSignal.timeout(8000),
    });
    assert.ok([401, 403, 404].includes(unauthed.status), `Unexpected public status ${unauthed.status}`);
    log("private", { directWithoutToken: unauthed.status, publicPorts: 0, listener: "127.0.0.1" });
  } finally {
    await sandbox.deletePortToken(privatePort.id);
  }

  browser = await chromium.launch({ channel: process.env.UI_BROWSER_CHANNEL || undefined });
  const session = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await session.newPage();
  await page.goto(forward.url);
  for (const [index, view] of ["Layout A", "Layout B"].entries()) {
    await page.getByRole("link", { name: view, exact: true }).click();
    await page.locator(`#product-${catalog.answerIds[index]}`).click();
    await page.getByRole("button", { name: "Choose this item" }).click();
    await page.getByRole("button", { name: "Task completed" }).waitFor();
  }
  await page.getByRole("radio", { name: "Layout B" }).check();
  await page.getByRole("button", { name: "Save preference" }).click();
  await page.getByText("Preference saved · Layout B").waitFor();
  const path = new URL(page.url()).search;
  const preferredLocalPort = new URL(forward.url).port;
  const browserState = await session.storageState();
  await session.close();
  await closeForward();
  await sandbox.stop();
  assert.equal(sandbox.status, "stopped");
  log("first_stop", { status: sandbox.status });

  await sandbox.start();
  const second = await startPreview();
  assert.notEqual(first, second);
  const replay = await browser.newContext({ storageState: browserState, viewport: { width: 390, height: 844 } });
  const reopened = await replay.newPage();
  await reopened.goto(forward.url + path);
  await reopened.getByText("Preference saved · Layout B").waitFor();
  await reopened.getByRole("heading", { name: catalog.products.find(({ id }) => id === catalog.answerIds[1]).name }).waitFor();
  await replay.close();
  const samePort = new URL(forward.url).port === preferredLocalPort;
  const manifest = {
    runId: catalog.runId, attempt: name, region: ARCHIL_REGION, productIds: catalog.answerIds,
    taskCompletions: 2, automatedBallots: 1, humanPreferencesObserved: 0,
    reopenedAfterStopStart: true, loopback: true, publicPorts: 0,
  };
  const payload = Buffer.from(JSON.stringify(manifest));
  const digest = createHash("sha256").update(payload).digest("hex");
  await sandbox.files.uploadFile(payload, "/opt/ui/manifest.json");
  await runChecked(`mkdir -p ${remote} && cp manifest.json ${remote}/manifest.pending && mv ${remote}/manifest.pending ${remote}/manifest.json && sync`);
  log("reopened", { ...manifest, samePort, digest });
  await closeForward();
  await sandbox.stop();
  assert.equal(sandbox.status, "stopped");
  log("sandbox_stopped", { status: sandbox.status });
  const verified = await archil.exec({
    disks: { shared: { disk, readOnly: true } },
    timeout: 30,
    command: `sha256sum /mnt/archil/shared/experiments/ui/${name}/manifest.json`,
  });
  assert.equal(verified.exitCode, 0);
  assert.equal(verified.stdout.split(" ")[0], digest);
  log("fresh_reader", { digest, status: "verified", sharedPath: `experiments/ui/${name}/manifest.json` });
} catch (error) {
  log("failure", { error: error.message });
  process.exitCode = 1;
} finally {
  await browser?.close().catch(() => {});
  await closeForward().catch(() => {});
  // A failed create can lose its acknowledgement. Reconcile only this exact unique name.
  if (!sandbox) [sandbox] = await archil.sandboxes.list({ name }).catch(() => []);
  if (sandbox) {
    await sandbox.refresh().catch(() => {});
    if (sandbox.status !== "stopped") await sandbox.stop();
    assert.equal(sandbox.status, "stopped");
    log("final_status", { status: sandbox.status });
  }
}
