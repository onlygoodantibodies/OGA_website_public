/**
 * Two defects found on one Europe PMC paper (Prekovic et al. 2021,
 * owner's review, 17 Dec 2026), driven in a real browser because both are
 * "the data was right and the page drew the wrong thing".
 *
 *   CHROMIUM_PATH=... xvfb-run -a node browser-extension/test/late_identity.mjs
 *
 *  1. A PAGE THAT NAMES ITSELF LATE. Europe PMC writes `citation_pmid` into
 *     <head> after its app renders. `/article/MED/<pmid>` carries the id in
 *     the address and was recognised; `/article/PMC/<pmcid>` does not, so the
 *     same paper was read as unnamed and the citation record never asked.
 *     Here the fixture writes its <meta> 1.5 s after load, into <head> only,
 *     which no body observer sees, and the marks must be redrawn with the
 *     looked-up application.
 *
 *  2. A MIXED RESULT WITH NO NEGATIVE IN IT. sc-126 is supportive for IP,
 *     Other bands present for WB, Limited support for IF. Its mark was split
 *     green/red and its label said "not supportive for WB, IF"; neither
 *     result is not supportive.
 *
 * The worker's index and citation table are pinned in memory, for the reason
 * `tabs.mjs` spells out at length: CI's network replaces both on install, and
 * the in-memory copy is what answers.
 */
import fs from "node:fs"; import http from "node:http"; import os from "node:os"; import path from "node:path";
import { chromium } from "playwright";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.join(here, "..");
const RRID = "AB_10859634";   // ab109535 in the bundled index
const PMID = "34272384";

const base = fs.readFileSync(path.join(here, "fixtures/paper.html"), "utf8");
// No citation metadata at all: the page as the content script first reads it.
const plain = base;
const late = base.replace("</body>", `<script>
  setTimeout(() => {
    const m = document.createElement("meta");
    m.name = "citation_pmid"; m.content = "${PMID}";
    document.head.appendChild(m);
  }, 1500);
</script></body>`);

const server = http.createServer((q, r) => {
  r.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  r.end(q.url.startsWith("/late") ? late : plain);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const origin = `http://127.0.0.1:${server.address().port}`;

const stage = fs.mkdtempSync(path.join(os.tmpdir(), "oga-late-"));
fs.cpSync(extRoot, stage, { recursive: true, filter: (s) => !s.includes("node_modules") });
const manifest = JSON.parse(fs.readFileSync(path.join(stage, "manifest.json"), "utf8"));
manifest.content_scripts[0].matches.push("http://127.0.0.1/*");
fs.writeFileSync(path.join(stage, "manifest.json"), JSON.stringify(manifest, null, 2));

// The bundled index, with ab109535 given sc-126's shape and the three
// western blot results switched on.
const INDEX = JSON.parse(fs.readFileSync(path.join(extRoot, "data/index.json"), "utf8"));
INDEX.wb_three_results = true;
INDEX.antibodies[RRID].a = { WB: 1, IP: 2, IF: 1, FC: 0 };
INDEX.antibodies[RRID].q = { WB: "ns", IF: "sd" };

const CITATIONS = {
  schema: 1, source: { citeab_data_through: "2026-05-05" },
  rrids: [RRID], tokens: [], papers: ["0:1"],   // 0x1 = WB
  years: [2021], by_title: {}, by_pmid: { [PMID]: 0 }, by_doi: {},
};

const context = await chromium.launchPersistentContext(
  fs.mkdtempSync(path.join(os.tmpdir(), "oga-late-profile-")), {
    headless: false,
    args: [`--disable-extensions-except=${stage}`, `--load-extension=${stage}`, "--no-sandbox"],
    ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
  });

const failures = [];
let passed = 0;
const check = (name, ok, detail) => {
  if (ok) { passed++; console.log(`  ok   ${name}`); }
  else { failures.push(`${name}\n    ${detail}`); console.log(`  FAIL ${name}`); }
};

async function markFor(page) {
  return page.evaluate(() => {
    const el = [...document.querySelectorAll("mark.oga-hl")]
      .find((m) => m.textContent.trim() === "ab109535");
    return el ? { cls: [...el.classList], label: el.getAttribute("aria-label"),
                  tile: el.dataset.ogaTile } : null;
  });
}

try {
  let [worker] = context.serviceWorkers();
  if (!worker) worker = await context.waitForEvent("serviceworker", { timeout: 15000 });
  await worker.evaluate(({ index, citations }) => {
    globalThis.getIndex = async () => index;
    globalThis.getCitations = async () => citations;
    globalThis.__ogaAsked = [];
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && /^oga:(get-index|find-paper)$/.test(msg.type)) {
        globalThis.__ogaAsked.push({ type: msg.type, pmid: msg.keys && msg.keys.pmid });
      }
      return false;
    });
  }, { index: INDEX, citations: CITATIONS });

  console.log("a mixed result with no negative in it:");
  const page = await context.newPage();
  await page.goto(`${origin}/plain.html`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("mark.oga-hl", { timeout: 15000 });
  await page.waitForTimeout(500);
  const mixed = await markFor(page);
  console.log("  mark:", JSON.stringify(mixed));
  check("is drawn mixed, green and yellow", mixed && mixed.cls.includes("oga-mixed")
    && mixed.cls.includes("oga-mixed-middle"), JSON.stringify(mixed));
  check("its label names both middle results", mixed
    && /other bands present for WB/.test(mixed.label)
    && /limited support for IF/.test(mixed.label), mixed && mixed.label);
  check("its label says not supportive of nothing", mixed
    && !/not supportive/.test(mixed.label), mixed && mixed.label);

  console.log("a page that names itself after the first reading:");
  const page2 = await context.newPage();
  await page2.goto(`${origin}/late.html`, { waitUntil: "domcontentloaded" });
  await page2.waitForSelector("mark.oga-hl", { timeout: 15000 });
  // The meta lands at 1.5 s and the clock's second reading is at 3 s.
  await page2.waitForFunction(() => {
    const el = [...document.querySelectorAll("mark.oga-hl")]
      .find((m) => m.textContent.trim() === "ab109535");
    return el && el.classList.contains("oga-yellow");
  }, null, { timeout: 15000 }).catch(() => {});
  const scoped = await markFor(page2);
  const asked = await worker.evaluate(() => globalThis.__ogaAsked);
  console.log("  asked:", JSON.stringify(asked));
  console.log("  mark:", JSON.stringify(scoped));
  check("the first reading named no paper", asked.some((a) => a.type === "oga:get-index" && !a.pmid),
    JSON.stringify(asked));
  check("the record was asked again once the page named itself",
    asked.some((a) => a.type === "oga:find-paper" && a.pmid === PMID), JSON.stringify(asked));
  check("the mark is redrawn for the looked-up western blot",
    scoped && scoped.cls.includes("oga-yellow") && scoped.tile === "bands", JSON.stringify(scoped));
  check("and its label says other bands present for WB",
    scoped && /other bands present for WB/.test(scoped.label), scoped && scoped.label);
  check("WB's qualifier is not read as part of IF's limited support",
    scoped && !/limited support for IF — detects the target, but is not selective/.test(scoped.label),
    scoped && scoped.label);
  const doubled = await page2.evaluate(() =>
    document.querySelectorAll("mark.oga-hl mark.oga-hl").length);
  check("no mark is drawn inside another", doubled === 0, `${doubled} nested marks`);
} finally {
  await context.close();
  server.close();
}

if (failures.length) {
  console.log(`\n${failures.length} late-identity check(s) failed:\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
console.log(`\nall ${passed} late-identity checks passed`);
