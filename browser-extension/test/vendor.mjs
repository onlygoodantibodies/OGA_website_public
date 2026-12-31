/**
 * Supplier-catalogue pages, in Chromium.
 *
 *   CHROMIUM_PATH=... xvfb-run -a node browser-extension/test/vendor.mjs
 *
 * The setting registers a content script at runtime, a different mechanism from
 * the one every journal page uses. This drives the extension's OWN code for it
 * (background.js::applySiteAccess). It used to carry a copy of that code, which
 * passed for as long as the original was broken in Firefox.
 *
 * Playwright cannot answer Chrome's permission prompt, so the host is granted in
 * the staged manifest instead. The prompt itself is covered in firefox.mjs.
 */
import fs from "node:fs"; import http from "node:http"; import os from "node:os"; import path from "node:path";
import { chromium } from "playwright";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.join(here, "..");

// A stand-in supplier product page: a catalogue number and enough antibody
// wording to clear the context gate, and nothing else.
const page_html = `<!doctype html><html><body>
  <h1>Anti-TDP-43 antibody [EPR5810]</h1>
  <p>Rabbit recombinant monoclonal antibody, catalogue number ab109535, for western blot.</p>
</body></html>`;
const server = http.createServer((_q, r) => {
  r.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  r.end(page_html);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const origin = `http://127.0.0.1:${server.address().port}`;

const stage = fs.mkdtempSync(path.join(os.tmpdir(), "oga-v-"));
fs.cpSync(extRoot, stage, { recursive: true, filter: (s) => !s.includes("node_modules") });

// Grant the stand-in host up front. The real toggle obtains the equivalent
// grant from optional_host_permissions via the browser's prompt; from here on
// the code path is identical.
const mp = path.join(stage, "manifest.json");
const m = JSON.parse(fs.readFileSync(mp, "utf8"));
m.host_permissions = [...(m.host_permissions || []), "http://127.0.0.1/*"];
m.optional_host_permissions = [...m.optional_host_permissions, "http://127.0.0.1/*"];
fs.writeFileSync(mp, JSON.stringify(m, null, 2));

const udd = fs.mkdtempSync(path.join(os.tmpdir(), "oga-vp-"));
const ctx = await chromium.launchPersistentContext(udd, {
  headless: false, executablePath: process.env.CHROMIUM_PATH,
  args: [`--disable-extensions-except=${stage}`, `--load-extension=${stage}`, "--no-sandbox"],
});
const sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent("serviceworker", { timeout: 10000 });

const failures = [];
let passed = 0;
function check(name, ok, detail) {
  if (ok) { passed++; console.log("  ok   " + name); }
  else { failures.push(`${name}\n    ${detail}`); console.log("  FAIL " + name + " — " + detail); }
}

const extId = new URL(sw.url()).host;
async function marks() {
  const page = await ctx.newPage();
  await page.goto(origin + "/p.html", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1500);
  const found = await page.$$eval("mark.oga-hl", (n) => n.length);
  await page.close();
  return found;
}

/* An update drops the registration and keeps the permission. */
for (let i = 0; i < 50; i++) {          // installing registers it; wait, or it lands after this
  if ((await sw.evaluate(() => chrome.scripting.getRegisteredContentScripts())).length) break;
  await new Promise((r) => setTimeout(r, 100));
}
await sw.evaluate(() => chrome.scripting.unregisterContentScripts());
check("nothing is marked without the registration", await marks() === 0, "marks appeared");

/* Opening settings puts it back, and the box says it is on. */
const options = await ctx.newPage();
await options.goto(`chrome-extension://${extId}/src/options.html`);
await options.waitForFunction(() => document.body.dataset.ready === "true", { timeout: 8000 });
check("the box shows the access the browser granted", await options.isChecked("#vendorSites"), "unticked");
check("the other box does not", !await options.isChecked("#allSites"), "ticked");
check("no journal is reported as withheld", await options.isHidden("#journals"), "the notice is showing");

const held = await sw.evaluate(() => chrome.scripting.getRegisteredContentScripts());
const files = m.content_scripts[0].js;
check("it loads the same files a journal page does",
  held.length === 1 && JSON.stringify(held[0].js) === JSON.stringify(files), JSON.stringify(held));
check("the supplier page is marked", await marks() > 0, "no marks appeared");

await ctx.close();
server.close();
if (failures.length) {
  console.error(`\n${failures.length} failing, ${passed} passing\n`);
  for (const f of failures) console.error("  FAIL " + f + "\n");
  process.exit(1);
}
console.log(`\nall ${passed} vendor checks passed`);
