/**
 * The real extension in a real Firefox.
 *
 *   npm run test:firefox            (FIREFOX_PATH=… to choose the build)
 *
 * Every other browser suite here is Chromium, because Playwright can load an
 * extension nowhere else, and "Firefox works" was inferred from the manifest.
 * It did not: until 0.4.12 "supplier catalogue pages" and "Run on any site" had
 * never marked a page in Firefox, under a ticked box reading "Saved".
 *
 * So this asserts what a READER sees -- marks on the page, the card's box, the
 * tick -- and never that a call was accepted. The extension under test is
 * unmodified, its hostnames are the real ones served from this machine, and the
 * permission prompt is Firefox's own, answered by pressing its buttons.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ADDON_ID, Firefox, sleep } from "./lib/firefox.mjs";
import { serve } from "./lib/site.mjs";

const extRoot = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const signed = (v) => path.join(extRoot, "signed", `oga-extension-${v}.xpi`);

const stage = fs.mkdtempSync(path.join(os.tmpdir(), "oga-ffs-"));
for (const part of ["manifest.json", "src", "data", "icons"]) {
  fs.cpSync(path.join(extRoot, part), path.join(stage, part), { recursive: true });
}

const HTML = `<!doctype html><title>A page</title><h1>Methods</h1>
  <p>Rabbit anti-TDP-43 antibody (Abcam, catalogue number ab109535) was used for western blot.</p>`;
const open = await serve(HTML);
const strict = await serve(HTML, { "Content-Security-Policy": "default-src 'self'; style-src 'self'" });

const JOURNAL = "www.nature.com";
const SUPPLIER = "www.abcam.com";
const PROXY = "nature-com.ezproxy.example.edu";      // a hostname no list can hold
const ADDED_LATER = "www.jacc.org";                  // joined the list in 0.1.7

const failures = [];
let passed = 0;
function check(name, ok, detail = "") {
  if (ok) { passed++; console.log("  ok   " + name); }
  else { failures.push(`${name}\n    ${detail}`); console.log("  FAIL " + name + " — " + detail); }
}

/** How many marks a reader sees at `host`. Waits for one if one is expected. */
async function marks(ff, host, expected = true, site = open) {
  await ff.goto(site.url(host));
  const count = () => ff.run(() => document.querySelectorAll("mark.oga-hl").length);
  for (let i = 0; i < (expected ? 50 : 12); i++) {
    if (await count()) { await sleep(300); return count(); }
    await sleep(100);
  }
  return 0;
}

async function settings(ff, base) {
  await ff.goto(base + "src/options.html");
  await ff.until("the settings page to fill in", () => document.body.dataset.ready === "true");
}
const ticked = (ff, id) => ff.run((x) => document.getElementById(x).checked, id);
const status = (ff) => ff.run(() => document.getElementById("status").textContent);
const finished = (ff) => ff.until("the save to finish",
  () => /^(Saved|Could|Done|Not)/.test(document.getElementById("status").textContent));

async function scenario(name, body) {
  console.log(`\n${name}`);
  const ff = await Firefox.launch();
  try { await body(ff); }
  catch (err) { check(name, false, err.message); }
  finally { await ff.close(); fs.rmSync(ff.profile, { recursive: true, force: true }); }
}

await scenario("A fresh install", async (ff) => {
  console.log(`  (Firefox ${ff.version})`);
  const base = await ff.install(stage);

  check("a journal page is marked", await marks(ff, JOURNAL) === 1);
  await settings(ff, base);
  check("no journal is reported as withheld", await ff.run(() => document.getElementById("journals").hidden));
  check("a supplier page is not marked, before it is asked for", await marks(ff, SUPPLIER, false) === 0);

  /* The card, on a publisher that forbids inline styles. */
  check("a page with a strict security policy is marked", await marks(ff, JOURNAL, true, strict) === 1);
  const card = await ff.run(async () => {
    document.querySelector("mark.oga-hl").dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 1000));
    const host = document.querySelector(".oga-card-host");
    const el = host && host.shadowRoot.querySelector(".card");
    if (!el) return null;
    const css = getComputedStyle(el);
    return { position: css.position, width: el.offsetWidth, background: css.backgroundColor };
  });
  check("its card is drawn as a card, not loose text",
    card && card.position === "absolute" && card.width > 200 && card.background !== "rgba(0, 0, 0, 0)",
    JSON.stringify(card));

  /* The toolbar panel, read while the journal page is the tab in front. */
  const journalTab = (await ff.m.send("WebDriver:GetWindowHandle")).value;
  const spare = await ff.newTab();
  await ff.goto(base + "src/options.html");
  await ff.m.send("WebDriver:SwitchToWindow", { handle: journalTab, focus: true });
  await ff.browser(async (id) => {
    const { ExtensionParent } = ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
    await ExtensionParent.apiManager.global.browserActionFor(WebExtensionPolicy.getByID(id).extension)
      .openPopup(window, true);
  }, ADDON_ID);
  await ff.m.send("WebDriver:SwitchToWindow", { handle: spare, focus: false });
  const panel = await ff.until("the toolbar panel", () => {
    const view = chrome.extension.getViews({ type: "popup" })[0];
    const d = view && view.document;
    if (!d || (d.getElementById("scanned").hidden === false && !d.getElementById("stamp").textContent)) return null;
    return { scanned: !d.getElementById("scanned").hidden,
             total: [...d.querySelectorAll("[id^='c-']")].reduce((n, e) => n + Number(e.textContent), 0) };
  });
  check("the toolbar panel counts the page's one mark",
    panel.scanned && panel.total === 1, JSON.stringify(panel));
  await ff.m.send("WebDriver:SwitchToWindow", { handle: spare, focus: true });

  /* Supplier pages: refuse, then allow after a long read. */
  await settings(ff, base);
  await ff.click("#vendorSites");
  await ff.click("#save");
  const prompt = await ff.waitPrompt();
  check("saving raises Firefox's own prompt, naming the suppliers", /abcam\.com/.test(prompt || ""), String(prompt));
  await ff.answer(false);
  await finished(ff);
  check("refusing unticks the box", await ticked(ff, "vendorSites") === false);
  check("and says why", /not given permission/.test(await status(ff)), await status(ff));

  await ff.click("#vendorSites");
  await ff.click("#save");
  await ff.waitPrompt();
  await sleep(6500);           // longer than the limit that used to give up
  check("it goes on waiting while the prompt is read", /Answer/.test(await status(ff)), await status(ff));
  await ff.answer(true);
  await finished(ff);
  check("allowing reports a plain save", /^Saved\. /.test(await status(ff)), await status(ff));
  check("SUPPLIER PAGES ARE MARKED", await marks(ff, SUPPLIER) === 1);
  check("an unlisted site is still left alone", await marks(ff, PROXY, false) === 0);

  await settings(ff, base);
  check("the box is ticked when the page is reopened", await ticked(ff, "vendorSites"));
  await ff.click("#vendorSites");
  await ff.click("#save");
  await finished(ff);
  check("unticking stops it", await marks(ff, SUPPLIER, false) === 0);

  /* Everywhere, with both boxes ticked by hand: one prompt, not two. */
  await settings(ff, base);
  await ff.click("#vendorSites");
  await ff.click("#allSites");
  await ff.click("#save");
  await ff.answer(true);
  await finished(ff);
  check("both boxes need one prompt only", await ff.waitPrompt(1000) === null);
  check("A PROXIED JOURNAL IS MARKED", await marks(ff, PROXY) === 1);
  check("supplier pages come with it", await marks(ff, SUPPLIER) === 1);
  check("a journal page is not marked twice", await marks(ff, JOURNAL) === 1);

  await settings(ff, base);
  await ff.click("#allSites");
  await ff.click("#save");
  await finished(ff);
  check("turning it off leaves supplier pages on", await marks(ff, SUPPLIER) === 1);
  check("and stops everywhere else", await marks(ff, PROXY, false) === 0);

  /* A preference still saves, with no prompt in the way. */
  await settings(ff, base);
  await ff.click("#showGrey");
  await ff.click("#save");
  await finished(ff);
  await settings(ff, base);
  check("an ordinary preference is remembered", await ticked(ff, "showGrey") === false);

  const errors = await ff.browser(() => Services.console.getMessageArray()
    .map((m) => m.message || String(m))
    .filter((m) => /moz-extension:/.test(m) && /Error|Unable|blocked/i.test(m)));
  check("Firefox logged no error from the extension", errors.length === 0, errors.slice(0, 3).join("\n    "));
});

await scenario("Updating from 0.4.11 with supplier pages allowed but not working", async (ff) => {
  let base = await ff.install(signed("0.4.11"), false);
  await ff.goto(base + "src/options.html");
  await ff.until("the old settings page", () => document.getElementById("showGrey").checked);
  await ff.click("#vendorSites");
  await ff.click("#save");
  await ff.answer(true);
  await sleep(1000);
  check("0.4.11 marks nothing there (the fault being fixed)", await marks(ff, SUPPLIER, false) === 0);
  base = await ff.install(stage);
  await sleep(1000);
  check("the update alone makes it work", await marks(ff, SUPPLIER) === 1);
  await settings(ff, base);
  check("and the box agrees", await ticked(ff, "vendorSites"));
});

await scenario("Updating from 0.1.5, before 23 journals joined the list", async (ff) => {
  await ff.install(signed("0.1.5"), false);
  const base = await ff.install(stage);
  check("Firefox withholds a journal the update added", await marks(ff, ADDED_LATER, false) === 0);
  await settings(ff, base);
  check("settings says so", await ff.run(() => !document.getElementById("journals").hidden));
  await ff.click("#allowJournals");
  await ff.answer(true);
  await finished(ff);
  check("one press allows it", await marks(ff, ADDED_LATER) === 1);
  await settings(ff, base);
  check("and the notice goes", await ff.run(() => document.getElementById("journals").hidden));
});

open.close();
strict.close();
fs.rmSync(stage, { recursive: true, force: true });
if (failures.length) {
  console.error(`\n${failures.length} failing, ${passed} passing\n`);
  for (const f of failures) console.error("  FAIL " + f + "\n");
  process.exit(1);
}
console.log(`\nall ${passed} Firefox checks passed`);
