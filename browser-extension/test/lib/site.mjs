/** One local HTTPS page, reachable under any hostname (see firefox.mjs). */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import https from "node:https";
import os from "node:os";
import path from "node:path";

export async function serve(html, headers = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "oga-cert-"));
  const key = path.join(dir, "k.pem"), cert = path.join(dir, "c.pem");
  execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
    "-subj", "/CN=localhost", "-keyout", key, "-out", cert], { stdio: "ignore" });
  const server = https.createServer({ key: fs.readFileSync(key), cert: fs.readFileSync(cert) }, (_q, r) => {
    r.writeHead(200, { "Content-Type": "text/html; charset=utf-8", ...headers });
    r.end(html);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  return { url: (host) => `https://${host}:${server.address().port}/product`, close: () => { server.closeAllConnections(); server.close(); } };
}
