// Runs Maersk's Akamai scripts in jsdom (no browser) and prints one telemetry token.
// Input on stdin: {html, akam, bmak, pageUrl, userAgent}
// jsdom does not contain these scripts: run this only in the sandbox maersk.py sets up.
import fs from "node:fs";
import { JSDOM, VirtualConsole } from "jsdom";

try {
  const payload = JSON.parse(fs.readFileSync(0, "utf8"));
  const { window } = new JSDOM(payload.html, {
    url: payload.pageUrl,
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole: new VirtualConsole(),
  });
  Object.defineProperty(window.navigator, "userAgent", {
    value: payload.userAgent,
    configurable: true,
  });
  window.eval(payload.akam);
  window.eval(payload.bmak);
  const token = window.bmak?.get_telemetry?.();
  if (typeof token !== "string" || !token) {
    throw new Error("bmak.get_telemetry gave no token");
  }
  fs.writeSync(1, token);
} catch (error) {
  // Only the message: Bun's own report starts with the failing line, here a huge minified one.
  fs.writeSync(2, String(error?.message ?? error));
  process.exit(1);
}
process.exit(0); // the page's timers would keep it alive
