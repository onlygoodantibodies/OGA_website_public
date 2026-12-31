"use strict";

const PREFERENCES = ["enabled", "showBlue", "showGrey", "patterns"];

/**
 * Where it runs: opt-in, and each box shows what the BROWSER has granted rather
 * than anything saved here (background.js::applySiteAccess).
 *
 * Read from the manifest so the supplier list exists in exactly one place. The
 * all-sites pattern lives in the same manifest key but is separately granted,
 * so it is filtered out: ticking "supplier sites" must never request everything.
 */
const ALL_SITES = "*://*/*";
const MANIFEST = chrome.runtime.getManifest();
const ACCESS = {
  allSites: [ALL_SITES],
  vendorSites: (MANIFEST.optional_host_permissions || []).filter((h) => h !== ALL_SITES),
};

const box = (id) => document.getElementById(id);

let statusTimer = null;
function setStatus(msg, ms = 2200) {
  clearTimeout(statusTimer);
  box("status").textContent = msg;
  if (ms) statusTimer = setTimeout(() => { box("status").textContent = ""; }, ms);
}

/** Supplier pages are part of "any site", so that box follows the first one
 *  while it is on, rather than offering a choice that changes nothing. */
let vendorOwn = false;
function lockVendor() {
  const all = box("allSites").checked;
  box("vendorSites").disabled = all;
  box("vendorSites").checked = all || vendorOwn;
  box("vendorIncluded").hidden = !all;
}

/** Draw the boxes from what is really running. Returns that, or null. */
async function showAccess() {
  const access = await chrome.runtime.sendMessage({ type: "oga:site-access" });
  // Shipped disabled: the browser's answer arrives after the page is drawn, and
  // would undo a tick made before it.
  box("allSites").disabled = false;
  box("vendorSites").disabled = false;
  if (!access || !access.ok) {
    console.error("[OGA] site access:", access && access.error);
    return null;
  }
  box("allSites").checked = access.running.allSites;
  vendorOwn = access.running.vendorSites;
  lockVendor();
  box("journals").hidden = access.journals;
  return access.running;
}

async function load() {
  const settings = await chrome.runtime.sendMessage({ type: "oga:get-settings" });
  for (const key of PREFERENCES) box(key).checked = Boolean(settings[key]);
  await showAccess();
  const { indexFetchedAt } = await chrome.storage.local.get("indexFetchedAt");
  if (indexFetchedAt) {
    box("stamp").textContent =
      "Characterisation data last refreshed " + new Date(indexFetchedAt).toLocaleString();
  }
  // Last, so a test (or a reader on a slow machine) can tell filled in from not
  // yet filled in.
  document.body.dataset.ready = "true";
}

/**
 * Ask the browser for access. MUST be called straight from a click: Firefox
 * refuses a prompt raised after an await.
 *
 * One request however many boxes are ticked, because a second prompt raised
 * while the first is open is easily missed. And NO TIME LIMIT: this waits on a
 * person reading a list of fifteen sites. It gave up after five seconds until
 * 0.4.12, unticked the box and reported a failure, while the reader was still
 * looking at the prompt.
 */
function ask(origins) {
  if (!origins.length) return Promise.resolve(true);
  setStatus("Answer your browser's question to finish…", 0);
  return chrome.permissions.request({ origins }).catch((err) => {
    console.error("[OGA] permission request:", err);
    return false;
  });
}

box("allSites").addEventListener("change", lockVendor);
box("vendorSites").addEventListener("change", () => { vendorOwn = box("vendorSites").checked; });

box("save").addEventListener("click", async () => {
  const wanted = { allSites: box("allSites").checked, vendorSites: vendorOwn };
  const settings = {};
  for (const key of PREFERENCES) settings[key] = box(key).checked;

  // Both of these start inside the click, and nothing is awaited before them.
  const drop = Object.keys(ACCESS).filter((k) => !wanted[k]).flatMap((k) => ACCESS[k]);
  const dropped = drop.length
    ? chrome.permissions.remove({ origins: drop }).catch(() => {}) : null;
  const asked = ask(Object.keys(ACCESS).filter((k) => wanted[k]).flatMap((k) => ACCESS[k]));

  // The preferences do not wait for the prompt: they need no permission, and a
  // reader may close this page without answering it.
  const saved = await chrome.runtime.sendMessage({ type: "oga:set-settings", settings })
    .catch((err) => ({ ok: false, error: err.message }));
  await dropped;
  const allowed = await asked;
  const running = await showAccess();

  if (!saved || !saved.ok) {
    setStatus("Could not save — see the browser console.", 6000);
    console.error("[OGA] settings save failed:", saved && saved.error);
    return;
  }
  const missing = [];
  if (wanted.allSites && !(running && running.allSites)) missing.push("any site");
  else if (wanted.vendorSites && !(running && running.vendorSites)) missing.push("supplier pages");
  if (missing.length) {
    setStatus(allowed
      ? `Saved, but running on ${missing[0]} could not be turned on.`
      : `Saved, but not running on ${missing[0]}: your browser was not given permission. `
        + "Press Save again and choose Allow.", 0);
    return;
  }
  setStatus("Saved. Reload any open pages to apply.", 6000);
});

box("allowJournals").addEventListener("click", async () => {
  const allowed = await ask(MANIFEST.content_scripts[0].matches);
  await showAccess();
  setStatus(allowed ? "Done. Reload any open pages to apply." : "Not changed.", 6000);
});

document.getElementById("refresh").addEventListener("click", async () => {
  setStatus("Refreshing…", 0);
  const resp = await chrome.runtime.sendMessage({ type: "oga:refresh-index" });
  setStatus(resp && resp.generated ? `Updated (data ${String(resp.generated).slice(0, 10)}).` : "Could not reach the portal — using the bundled copy.", 3500);
  const { indexFetchedAt } = await chrome.storage.local.get("indexFetchedAt");
  if (indexFetchedAt) {
    document.getElementById("stamp").textContent =
      "Characterisation data last refreshed " + new Date(indexFetchedAt).toLocaleString();
  }
});

load();
