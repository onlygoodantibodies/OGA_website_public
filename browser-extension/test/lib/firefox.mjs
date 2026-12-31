/**
 * Drive a real Firefox, with nothing to install but Firefox itself.
 *
 * Playwright can load an extension in Chromium and nowhere else, so until
 * 0.4.12 nothing here had ever run in Firefox. This speaks Marionette, the
 * remote-control protocol built into every Firefox build (it is what
 * geckodriver wraps), over a plain socket.
 *
 * Two contexts, and the second is the reason for doing it this way. "content"
 * is an ordinary page. "chrome" is the browser's own window, where the
 * permission prompt is drawn, so a test can press Allow or Deny on the prompt a
 * reader sees rather than granting the access some other way.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";

export const ADDON_ID = "extension@onlygoodantibodies.co.uk";
const ELEMENT = "element-6066-11e4-a52e-4f735466cecf";
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

class Marionette {
  constructor(socket) {
    this.socket = socket;
    this.buffer = Buffer.alloc(0);
    this.waiting = new Map();
    this.id = 0;
    this.hello = new Promise((r) => { this.onHello = r; });
    socket.on("data", (d) => { this.buffer = Buffer.concat([this.buffer, d]); this.drain(); });
    socket.on("close", () => {
      for (const { reject } of this.waiting.values()) reject(new Error("Firefox closed the connection"));
      this.waiting.clear();
    });
    socket.on("error", () => {});
  }

  // Frames are `<byte length>:<json>`.
  drain() {
    for (;;) {
      const colon = this.buffer.indexOf(58);
      if (colon < 0) return;
      const size = Number(this.buffer.subarray(0, colon).toString());
      if (this.buffer.length < colon + 1 + size) return;
      const msg = JSON.parse(this.buffer.subarray(colon + 1, colon + 1 + size).toString());
      this.buffer = this.buffer.subarray(colon + 1 + size);
      if (!Array.isArray(msg)) { this.onHello(msg); continue; }
      const [, id, error, result] = msg;
      const w = this.waiting.get(id);
      if (!w) continue;
      this.waiting.delete(id);
      if (error) w.reject(new Error(`${w.name}: ${error.error}: ${error.message}`));
      else w.resolve(result);
    }
  }

  send(name, params = {}) {
    const id = ++this.id;
    const body = Buffer.from(JSON.stringify([0, id, name, params]));
    return new Promise((resolve, reject) => {
      this.waiting.set(id, { resolve, reject, name });
      this.socket.write(Buffer.concat([Buffer.from(`${body.length}:`), body]));
    });
  }
}

export class Firefox {
  /** `profile` reuses an existing profile, which is how a restart is tested. */
  static async launch({ binary = process.env.FIREFOX_PATH || "firefox", profile, prefs = {} } = {}) {
    const ff = new Firefox();
    const port = await freePort();
    ff.binary = binary;
    ff.prefs = prefs;
    ff.profile = profile || fs.mkdtempSync(path.join(os.tmpdir(), "oga-ff-"));
    const all = {
      "marionette.port": port,
      "browser.shell.checkDefaultBrowser": false,
      "browser.startup.page": 0,
      "browser.aboutwelcome.enabled": false,
      "datareporting.policy.dataSubmissionEnabled": false,
      "toolkit.telemetry.reportingpolicy.firstRun": false,
      "app.update.disabledForTesting": true,
      "extensions.update.enabled": false,
      // Every hostname is this machine, so a test can serve its own page at
      // https://www.abcam.com:<port>/ and the UNMODIFIED extension treats it as
      // the supplier's. No test depends on, or reaches, a real website.
      "network.dns.forceResolve": "127.0.0.1",
      "network.proxy.type": 0,
      // Off by default for a reader too fast to have read the prompt; a test is.
      "security.notification_enable_delay": 0,
      ...prefs,
    };
    fs.writeFileSync(path.join(ff.profile, "user.js"),
      Object.entries(all).map(([k, v]) => `user_pref(${JSON.stringify(k)}, ${JSON.stringify(v)});`).join("\n"));
    ff.log = "";
    const args = ["-marionette", "-remote-allow-system-access", "-no-remote", "-profile", ff.profile];
    if (!process.env.DISPLAY) args.unshift("-headless");
    ff.proc = spawn(binary, args, {
      stdio: ["ignore", "pipe", "pipe"],
      // Newer builds take this in place of the flag above; each ignores the other.
      env: { ...process.env, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS: "1" },
    });
    const failed = new Promise((_, reject) => ff.proc.once("error", reject));
    failed.catch(() => {});
    for (const s of [ff.proc.stdout, ff.proc.stderr]) s.on("data", (d) => { ff.log += d; });

    const connect = async () => {
      for (let i = 0; i < 150; i++) {
        if (ff.proc.exitCode !== null) throw new Error(`Firefox exited: ${ff.log.slice(-800)}`);
        const socket = await new Promise((r) => {
          const s = net.connect(port, "127.0.0.1");
          s.once("connect", () => r(s));
          s.once("error", () => r(null));
        });
        if (socket) return socket;
        await sleep(200);
      }
      throw new Error("Firefox never opened its remote-control port");
    };
    ff.m = new Marionette(await Promise.race([connect(), failed]));
    await ff.m.hello;
    const session = await ff.m.send("WebDriver:NewSession", { acceptInsecureCerts: true });
    ff.version = session.capabilities.browserVersion;
    await ff.m.send("WebDriver:SetTimeouts", { script: 30000, pageLoad: 60000 });
    return ff;
  }

  /** Run `fn` in the page. It may be async; arguments must be JSON. */
  async run(fn, ...args) {
    const script = `const done = arguments[arguments.length - 1];
      (async () => (${fn})(...Array.from(arguments).slice(0, -1)))()
        .then((v) => done({ ok: v === undefined ? null : v }), (e) => done({ err: String(e && e.message || e) }));`;
    const { value } = await this.m.send("WebDriver:ExecuteAsyncScript", { script, args, sandbox: this.system ? "system" : null });
    if (value.err) throw new Error(value.err);
    return value.ok;
  }

  /** Run `fn` in the browser's own window, with system privileges. */
  async browser(fn, ...args) {
    await this.m.send("Marionette:SetContext", { value: "chrome" });
    this.system = true;
    try { return await this.run(fn, ...args); }
    finally {
      this.system = false;
      await this.m.send("Marionette:SetContext", { value: "content" });
    }
  }

  async until(what, fn, ...args) {
    const end = Date.now() + 10000;
    for (;;) {
      const v = await this.run(fn, ...args).catch(() => null);
      if (v) return v;
      if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
      await sleep(100);
    }
  }

  goto(url) { return this.m.send("WebDriver:Navigate", { url }); }

  /** A real click, so the page has the user gesture a permission needs. */
  async click(selector) {
    const { value } = await this.m.send("WebDriver:FindElement", { using: "css selector", value: selector });
    await this.m.send("WebDriver:ElementClick", { id: value[ELEMENT] });
  }

  async newTab() {
    const { handle } = await this.m.send("WebDriver:NewWindow", { type: "tab", focus: true });
    await this.m.send("WebDriver:SwitchToWindow", { handle, focus: true });
    return handle;
  }

  async install(file, temporary = true) {
    await this.m.send("Addon:Install", { path: file, temporary });
    return this.extensionBase();
  }

  /** moz-extension://<uuid>/ — the uuid differs in every profile. */
  extensionBase() {
    return this.browser(async (id) => {
      for (let i = 0; i < 100; i++) {
        const p = WebExtensionPolicy.getByID(id);
        if (p && p.active) return p.getURL("");
        await new Promise((r) => setTimeout(r, 100));
      }
      throw new Error("the extension never became active");
    }, ADDON_ID);
  }

  /** The permission prompt on screen now: its words, or null. */
  prompt() {
    return this.browser(() => {
      const n = [...document.querySelectorAll("popupnotification")]
        .find((x) => x.id.startsWith("addon-webext-permissions") && x.closest("panel")?.state === "open");
      return n ? n.closest("panel").textContent.replace(/\s+/g, " ").trim().slice(0, 1500) || "(open)" : null;
    });
  }

  async waitPrompt(ms = 5000) {
    for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) {
      const p = await this.prompt();
      if (p) return p;
    }
    return null;
  }

  /** Press the prompt's own button. */
  async answer(allow) {
    if (!await this.waitPrompt()) throw new Error("no permission prompt appeared");
    await this.browser((yes) => {
      const n = [...document.querySelectorAll("popupnotification")]
        .find((x) => x.id.startsWith("addon-webext-permissions") && x.closest("panel")?.state === "open");
      (yes ? n.button : n.secondaryButton).click();
    }, allow);
  }

  granted() {
    return this.browser(async (id) => {
      const { ExtensionPermissions } = ChromeUtils.importESModule("resource://gre/modules/ExtensionPermissions.sys.mjs");
      return (await ExtensionPermissions.get(id)).origins;
    }, ADDON_ID);
  }

  async close() {
    await this.m.send("Marionette:Quit", { flags: ["eForceQuit"] }).catch(() => {});
    await Promise.race([new Promise((r) => (this.proc.exitCode !== null ? r() : this.proc.once("exit", r))), sleep(8000)]);
    if (this.proc.exitCode === null) this.proc.kill("SIGKILL");
  }
}
